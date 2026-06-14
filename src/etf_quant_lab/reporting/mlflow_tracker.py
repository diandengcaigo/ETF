"""MLflow experiment tracking integration.

Logs backtest parameters, metrics, and artifacts to MLflow.
Uses local file mode (mlruns/ directory) — no server required.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from etf_quant_lab.backtest.native_engine import BacktestResult


class MLflowTracker:
    """Thin wrapper around MLflow for experiment tracking.

    Usage:
        tracker = MLflowTracker()
        tracker.start_run(strategy="momentum_top1", start="2022-01-01")
        tracker.log_result(result)
        tracker.end_run()
    """

    def __init__(self, tracking_uri: Optional[str] = None) -> None:
        self._mlflow = None
        self._active = False
        self._run_id: Optional[str] = None

        try:
            import mlflow
            self._mlflow = mlflow
            if tracking_uri:
                mlflow.set_tracking_uri(tracking_uri)
            else:
                mlflow.set_tracking_uri(f"file://{Path.cwd()}/mlruns")
            mlflow.set_experiment("etf_quant_lab")
            self._active = True
        except ImportError:
            self._active = False

    @property
    def is_available(self) -> bool:
        return self._active

    def start_run(self, **params) -> Optional[str]:
        """Start an MLflow run with parameters."""
        if not self._active:
            return None
        self._mlflow.start_run()
        self._run_id = self._mlflow.active_run().info.run_id
        for key, value in params.items():
            self._mlflow.log_param(key, value)
        return self._run_id

    def log_result(self, result: BacktestResult) -> None:
        """Log backtest result metrics to MLflow."""
        if not self._active:
            return
        metrics = {
            "total_return_pct": result.total_return_pct,
            "annualized_return_pct": result.annualized_return_pct,
            "annualized_volatility_pct": result.annualized_volatility_pct,
            "sharpe_ratio": result.sharpe_ratio,
            "max_drawdown_pct": result.max_drawdown_pct,
            "final_nav": result.final_nav,
        }
        self._mlflow.log_metrics(metrics)

    def log_artifact(self, path: str) -> None:
        """Log an artifact file."""
        if not self._active:
            return
        self._mlflow.log_artifact(path)

    def end_run(self) -> None:
        """End the current MLflow run."""
        if not self._active:
            return
        self._mlflow.end_run()
        self._run_id = None
