"""CLI script to initialize the database and seed reference data + 50 clients."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from database.session import get_session_factory, init_db  # noqa: E402
from schemas.api import SimCreateRequest  # noqa: E402
from simulation.runner import SimulationCoordinator  # noqa: E402


def main() -> None:
    init_db()
    db = get_session_factory()()
    try:
        coord = SimulationCoordinator()
        sim = coord.create_simulation(
            db,
            SimCreateRequest(name="APMS Seeded Simulation", seed=42, total_days=504, num_clients=50),
        )
        print(f"Seeded simulation {sim.id} with 50 clients and 504 days of market prices.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
