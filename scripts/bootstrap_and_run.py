"""Idempotent bootstrap script for Docker startup: initializes DB and runs sample 2-year simulation if empty."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from config import get_settings  # noqa: E402
from database.session import get_session_factory, init_db  # noqa: E402
from models.simulation import SimulationRun  # noqa: E402
from schemas.api import SimCreateRequest  # noqa: E402
from simulation.runner import SimulationCoordinator  # noqa: E402


def main() -> None:
    settings = get_settings()
    init_db()
    db = get_session_factory()()
    try:
        existing = db.query(SimulationRun).count()
        if existing == 0:
            coord = SimulationCoordinator()
            sim = coord.create_simulation(
                db,
                SimCreateRequest(
                    name="APMS Two-Year Sample Evaluation",
                    seed=settings.default_simulation_seed,
                    total_days=settings.default_simulation_days,
                    num_clients=settings.default_num_clients,
                ),
            )
            sim = coord.run_simulation(db, sim.id)
            print(
                f"Bootstrap complete: simulation={sim.id} status={sim.status} "
                f"summary={sim.metrics_summary}"
            )
        else:
            print(f"Database already initialized with {existing} simulation run(s).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
