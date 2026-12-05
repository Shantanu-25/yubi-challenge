"""Empirical performance benchmarking script for APMS (1x and 10x workloads)."""

import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from database.session import get_engine, init_db, reset_engine, get_session_factory  # noqa: E402
from reporting.service import build_system_report  # noqa: E402
from schemas.api import SimCreateRequest  # noqa: E402
from simulation.runner import SimulationCoordinator  # noqa: E402
from models.audit import AgentExecutionLog  # noqa: E402
from sqlalchemy import select  # noqa: E402


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    return round(float(np.percentile(values, pct)), 4)


def run_benchmark_case(label: str, num_clients: int, total_days: int, seed: int = 42) -> dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_url = f"sqlite:///{Path(tmpdir, 'bench.db').as_posix()}"
        reset_engine(db_url)
        init_db()
        db = get_session_factory()()
        proc = psutil.Process(os.getpid())
        mem_before_mb = proc.memory_info().rss / (1024 * 1024)

        try:
            coord = SimulationCoordinator()
            t_create_0 = time.perf_counter()
            sim = coord.create_simulation(
                db,
                SimCreateRequest(
                    name=f"Benchmark {label}",
                    seed=seed,
                    total_days=total_days,
                    num_clients=num_clients,
                ),
            )
            create_s = time.perf_counter() - t_create_0

            t_run_0 = time.perf_counter()
            sim = coord.run_simulation(db, sim.id)
            run_s = time.perf_counter() - t_run_0

            mem_after_mb = proc.memory_info().rss / (1024 * 1024)
            report = build_system_report(db, sim.id)

            # Extract per-agent latency percentiles from persisted logs
            logs = db.execute(
                select(AgentExecutionLog.agent_name, AgentExecutionLog.duration_ms).where(
                    AgentExecutionLog.simulation_run_id == sim.id
                )
            ).all()
            by_agent: dict[str, list[float]] = {}
            for name, dur in logs:
                by_agent.setdefault(name, []).append(dur)

            agent_latencies = {
                name: {
                    "count": len(vals),
                    "p50_ms": _percentile(vals, 50),
                    "p95_ms": _percentile(vals, 95),
                    "p99_ms": _percentile(vals, 99),
                }
                for name, vals in sorted(by_agent.items())
            }

            return {
                "case": label,
                "num_clients": num_clients,
                "total_days": total_days,
                "client_day_evaluations": num_clients * total_days,
                "setup_seconds": round(create_s, 3),
                "simulation_seconds": round(run_s, 3),
                "total_seconds": round(create_s + run_s, 3),
                "peak_rss_mb": round(max(mem_before_mb, mem_after_mb), 2),
                "initial_aum": str(report.initial_aum),
                "final_aum": str(report.final_aum),
                "aggregate_return_pct": report.aggregate_return_pct,
                "total_proposed_orders": report.total_proposed_orders,
                "total_approved_orders": report.total_approved_orders,
                "total_rejected_orders": report.total_rejected_orders,
                "total_executed_orders": report.total_executed_orders,
                "compliance_breaches_executed": report.compliance_breaches_executed,
                "agent_latencies": agent_latencies,
            }
        finally:
            db.close()
            get_engine().dispose()


def main() -> None:
    env_info = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "total_ram_gb": round(psutil.virtual_memory().total / (1024 ** 3), 2),
    }
    results = {
        "environment": env_info,
        "benchmarks": [
            run_benchmark_case("baseline_50_clients_504_days", num_clients=50, total_days=504),
            run_benchmark_case("scale_10x_500_clients_60_days", num_clients=500, total_days=60),
        ],
    }
    out_path = ROOT / "benchmark_results.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
