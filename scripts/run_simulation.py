"""CLI script to run a complete 2-year (504-day) 50-client APMS simulation."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from database.session import get_session_factory, init_db  # noqa: E402
from reporting.service import build_system_report  # noqa: E402
from schemas.api import SimCreateRequest  # noqa: E402
from simulation.runner import SimulationCoordinator  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Run APMS portfolio simulation")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--days", type=int, default=504)
    parser.add_argument("--clients", type=int, default=50)
    args = parser.parse_args()

    init_db()
    db = get_session_factory()()
    try:
        coord = SimulationCoordinator()
        sim = coord.create_simulation(
            db,
            SimCreateRequest(
                name=f"APMS {args.days}d-{args.clients}c",
                seed=args.seed,
                total_days=args.days,
                num_clients=args.clients,
            ),
        )
        sim = coord.run_simulation(db, sim.id)
        report = build_system_report(db, sim.id)
        print(report.model_dump_json(indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
