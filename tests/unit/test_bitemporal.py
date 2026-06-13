"""Tests for Bitemporal Contract."""

from datetime import date, datetime, timedelta

import pytest

from etf_quant_lab.domain.bitemporal import (
    BitemporalRecord,
    BitemporalQuery,
    validate_no_future_observation,
)


class TestBitemporalRecord:
    """BitemporalRecord unit tests."""

    def test_create_basic(self):
        r = BitemporalRecord.create(
            valid_from=date(2024, 1, 1),
            payload={"symbol": "SH.510300", "benchmark": "CSI300"},
        )
        assert r.valid_from == date(2024, 1, 1)
        assert r.valid_to is None  # open-ended
        assert r.payload["benchmark"] == "CSI300"
        assert len(r.record_hash) == 64  # SHA-256

    def test_valid_to_must_be_after_valid_from(self):
        with pytest.raises(ValueError, match="valid_to"):
            BitemporalRecord(
                valid_from=date(2024, 6, 1),
                valid_to=date(2024, 1, 1),  # before valid_from!
                observed_at=datetime(2024, 6, 1, 8, 0),
                payload={"benchmark": "CSI500"},
            )

    def test_hash_deterministic(self):
        """Same payload should produce same hash."""
        h1 = BitemporalRecord.compute_hash({"a": 1, "b": 2})
        h2 = BitemporalRecord.compute_hash({"b": 2, "a": 1})  # different key order
        assert h1 == h2

    def test_hash_different(self):
        """Different payloads should produce different hashes."""
        h1 = BitemporalRecord.compute_hash({"benchmark": "CSI300"})
        h2 = BitemporalRecord.compute_hash({"benchmark": "CSI500"})
        assert h1 != h2

    def test_frozen(self):
        """Records should be immutable."""
        r = BitemporalRecord.create(
            valid_from=date(2024, 1, 1),
            payload={"symbol": "SH.510300"},
        )
        with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
            r.valid_from = date(2024, 1, 2)  # type: ignore


class TestBitemporalVisibility:
    """Point-in-time visibility rules."""

    def test_visible_within_valid_range(self):
        """A record should be visible when business_time is within [valid_from, valid_to)."""
        r = BitemporalRecord.create(
            valid_from=date(2024, 1, 1),
            valid_to=date(2024, 12, 31),
            payload={"symbol": "SH.510300"},
            observed_at=datetime(2024, 1, 1, 8, 0),
        )
        assert r.is_visible_at(date(2024, 6, 15))  # Mid-year
        assert not r.is_visible_at(date(2023, 12, 31))  # Before valid_from
        assert not r.is_visible_at(date(2024, 12, 31))  # valid_to is exclusive

    def test_open_ended_valid_to(self):
        """A record with valid_to=None is visible indefinitely (in business time)."""
        r = BitemporalRecord.create(
            valid_from=date(2024, 1, 1),
            payload={"symbol": "SH.510300"},
            observed_at=datetime(2024, 1, 1, 8, 0),
        )
        assert r.is_visible_at(date(2025, 12, 31))
        assert r.is_visible_at(date(2030, 1, 1))

    def test_not_visible_before_observed(self):
        """The key PIT rule: a fact observed on June 3 is NOT visible at June 2."""
        r = BitemporalRecord.create(
            valid_from=date(2024, 6, 1),
            payload={"benchmark": "CSI500"},  # benchmark changed
            observed_at=datetime(2024, 6, 3, 8, 0),  # observed on June 3
        )
        # Query at June 2 system time: should NOT see the change
        assert not r.is_visible_at(
            date(2024, 6, 2),
            as_of_system_time=datetime(2024, 6, 2, 18, 0),
        )
        # Query at June 3 system time: SHOULD see it
        assert r.is_visible_at(
            date(2024, 6, 2),
            as_of_system_time=datetime(2024, 6, 3, 12, 0),
        )

    def test_visible_without_system_time(self):
        """Without as_of_system_time, all records are visible (current-state view)."""
        r = BitemporalRecord.create(
            valid_from=date(2024, 6, 1),
            payload={"benchmark": "CSI500"},
            observed_at=datetime(2024, 6, 3, 8, 0),  # future observation
        )
        # Without system time, visible (show me everything we know now)
        assert r.is_visible_at(date(2024, 6, 2))  # No as_of filter


class TestBitemporalQuery:
    """Bitemporal query execution."""

    @pytest.fixture
    def instrument_records(self):
        """Simulate a benchmark index change for an ETF.

        SH.510300 benchmark changes from CSI300 to CSI500 on 2024-06-01,
        but the platform only learns about it on 2024-06-03.
        """
        return [
            BitemporalRecord.create(
                valid_from=date(2024, 1, 1),
                valid_to=date(2024, 6, 1),
                payload={"symbol": "SH.510300", "benchmark": "CSI300"},
                observed_at=datetime(2024, 1, 1, 8, 0),
            ),
            BitemporalRecord.create(
                valid_from=date(2024, 6, 1),
                payload={"symbol": "SH.510300", "benchmark": "CSI500"},
                observed_at=datetime(2024, 6, 3, 8, 0),
            ),
        ]

    def test_query_before_change_observed(self, instrument_records):
        """On June 1 (business time), old record is still visible (still within valid range).
        
        The change happened on June 1 but observed on June 3.
        Querying at June 1 with system time June 2 should see old (CSI300).
        Querying at June 2 with system time June 2 should return None (gap — old expired, new not yet observed).
        """
        # June 1 still within old record's valid range (valid_to=June 1 exclusive, so May 31 is last day)
        # Actually, valid_to=June 1 means valid until May 31. On June 1, old record expired.
        # Let's query May 31 instead:
        query = BitemporalQuery(
            business_time=date(2024, 5, 31),
            as_of=datetime(2024, 6, 2, 18, 0),
        )
        result = query.execute(instrument_records)
        assert result is not None
        assert result.payload["benchmark"] == "CSI300"
        
        # June 2: old expired, new not yet observed → gap
        query2 = BitemporalQuery(
            business_time=date(2024, 6, 2),
            as_of=datetime(2024, 6, 2, 18, 0),
        )
        result2 = query2.execute(instrument_records)
        assert result2 is None  # Correct: gap — data not yet available

    def test_query_after_change_observed(self, instrument_records):
        """On June 4, we should see CSI500 (new benchmark)."""
        query = BitemporalQuery(
            business_time=date(2024, 6, 4),
            as_of=datetime(2024, 6, 4, 18, 0),
        )
        result = query.execute(instrument_records)
        assert result is not None
        assert result.payload["benchmark"] == "CSI500"

    def test_query_before_first_record(self, instrument_records):
        """Before any record's valid_from, should return None."""
        query = BitemporalQuery(
            business_time=date(2023, 12, 31),
            as_of=datetime(2024, 1, 1, 0, 0),
        )
        result = query.execute(instrument_records)
        assert result is None

    def test_execute_all(self, instrument_records):
        """execute_all should return all visible records."""
        query = BitemporalQuery(
            business_time=date(2024, 7, 1),
            as_of=datetime(2024, 7, 1, 18, 0),
        )
        results = query.execute_all(instrument_records)
        # Only the second record (valid_from=2024-06-01, no valid_to) should be visible
        assert len(results) == 1
        assert results[0].payload["benchmark"] == "CSI500"


class TestValidateNoFutureObservation:
    """Future observation validation."""

    def test_past_observations_pass(self):
        r = BitemporalRecord.create(
            valid_from=date(2024, 1, 1),
            payload={"symbol": "TEST"},
            observed_at=datetime(2024, 1, 1, 8, 0),
        )
        # Should not raise
        validate_no_future_observation([r])

    def test_future_observation_rejected(self):
        """observed_at in the future should be rejected."""
        future = datetime.now() + timedelta(days=30)
        r = BitemporalRecord.create(
            valid_from=date(2024, 1, 1),
            payload={"symbol": "SH.510300", "benchmark": "CSI300"},
            observed_at=future,
        )
        with pytest.raises(ValueError, match="future observed_at"):
            validate_no_future_observation([r])

    def test_mixed_observations_rejected(self):
        """At least one future observation should reject the batch."""
        past = datetime(2024, 1, 1, 8, 0)
        future = datetime.now() + timedelta(days=30)
        records = [
            BitemporalRecord.create(
                valid_from=date(2024, 1, 1), payload={"symbol": "A"}, observed_at=past
            ),
            BitemporalRecord.create(
                valid_from=date(2024, 1, 1), payload={"symbol": "B"}, observed_at=future
            ),
        ]
        with pytest.raises(ValueError, match="future observed_at"):
            validate_no_future_observation(records)
