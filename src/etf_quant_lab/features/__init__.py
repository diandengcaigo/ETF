"""Feature engineering — PIT-constrained factor computation."""

from etf_quant_lab.features.availability import (
    FeatureAvailabilityContract,
    AsofJoinRule,
    FitScope,
    FEATURE_CONTRACTS_V1,
)
from etf_quant_lab.features.factors import (
    FactorResult,
    compute_factor,
    compute_ret_n,
    compute_vol_n,
    compute_cross_sectional_rank,
)
from etf_quant_lab.features.cross_section import (
    PITCrossSection,
    CrossSectionResult,
    GateBEvidence,
)

__all__ = [
    "FeatureAvailabilityContract",
    "AsofJoinRule",
    "FitScope",
    "FEATURE_CONTRACTS_V1",
    "FactorResult",
    "compute_factor",
    "compute_ret_n",
    "compute_vol_n",
    "compute_cross_sectional_rank",
    "PITCrossSection",
    "CrossSectionResult",
    "GateBEvidence",
]
