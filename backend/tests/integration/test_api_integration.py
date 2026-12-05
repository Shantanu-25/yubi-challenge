"""Integration tests covering all FastAPI endpoints, simulation controls, and coordinator lifecycle."""

import time
from uuid import uuid4

from fastapi.testclient import TestClient

from database.session import get_db, reset_engine
from main import create_app


def test_full_api_and_simulation_lifecycle(test_db_url, session_factory):
    reset_engine(test_db_url)
    app = create_app()

    def _override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        # 1. Health & Assets
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        assert r.json()["database"] == "ok"

        assets = client.get("/api/v1/assets").json()
        assert len(assets) == 18

        # Empty market prices before simulation creation
        assert client.get("/api/v1/market/prices").json() == []

        # 2. Create simulation & run synchronously
        r = client.post(
            "/api/v1/simulations",
            json={"name": "API E2E", "seed": 42, "total_days": 10, "num_clients": 20},
        )
        assert r.status_code == 201
        sim_id = r.json()["id"]

        assert client.get("/api/v1/simulations").status_code == 200
        assert client.get(f"/api/v1/simulations/{sim_id}/status").json()["status"] == "PENDING"

        r = client.post(f"/api/v1/simulations/{sim_id}/start?sync=true")
        assert r.status_code == 202
        assert r.json()["status"] == "COMPLETED"

        # Market prices with & without symbol filter
        all_px = client.get(f"/api/v1/market/prices?sim_run_id={sim_id}&limit=100").json()
        assert len(all_px) == 100
        etf_px = client.get(f"/api/v1/market/prices?sim_run_id={sim_id}&symbol=ETF_SP500").json()
        assert len(etf_px) == 10

        # 3. Dashboard & Clients
        dash = client.get(f"/api/v1/dashboard/summary?sim_run_id={sim_id}").json()
        assert dash["managed_accounts"] == 20
        assert dash["compliance_violations_executed"] == 0
        assert dash["total_executed_trades"] > 0

        clients = client.get("/api/v1/clients?risk_tolerance=CONSERVATIVE").json()
        assert len(clients) > 0
        cid = clients[0]["id"]
        assert client.get(f"/api/v1/clients/{cid}").status_code == 200
        assert client.get(f"/api/v1/portfolios/{cid}/holdings").status_code == 200
        perf = client.get(f"/api/v1/portfolios/{cid}/performance").json()
        assert len(perf["snapshots"]) == 10

        # 4. Governance, Agent Logs & Reports
        assert len(client.get(f"/api/v1/agents/status?sim_run_id={sim_id}").json()) == 7
        assert len(client.get(f"/api/v1/agents/logs?sim_run_id={sim_id}&limit=10").json()) == 10
        assert len(client.get(f"/api/v1/orders/proposed?sim_run_id={sim_id}").json()) > 0
        assert len(client.get(f"/api/v1/compliance/validations?sim_run_id={sim_id}&decision=APPROVED").json()) > 0
        assert len(client.get(f"/api/v1/executions?sim_run_id={sim_id}").json()) > 0

        sys_rep = client.get(f"/api/v1/reports/simulation/{sim_id}").json()
        assert sys_rep["compliance_breaches_executed"] == 0
        assert client.get(f"/api/v1/reports/client/{cid}?sim_run_id={sim_id}").status_code == 200

        # 5. Reset & Background Start/Pause/Resume
        reset_res = client.post(f"/api/v1/simulations/{sim_id}/reset")
        assert reset_res.status_code == 200
        new_sim_id = reset_res.json()["id"]
        assert new_sim_id != sim_id

        bg_start = client.post(f"/api/v1/simulations/{new_sim_id}/start")
        assert bg_start.status_code == 202

        # Wait briefly for background thread completion
        for _ in range(40):
            st = client.get(f"/api/v1/simulations/{new_sim_id}/status").json()["status"]
            if st == "COMPLETED":
                break
            time.sleep(0.25)
        assert st == "COMPLETED"

        # 6. Error status codes (404)
        missing = str(uuid4())
        assert client.get(f"/api/v1/clients/{missing}").status_code == 404
        assert client.get(f"/api/v1/portfolios/{missing}/holdings").status_code == 404
        assert client.get(f"/api/v1/portfolios/{missing}/performance").status_code == 404
        assert client.get(f"/api/v1/simulations/{missing}/status").status_code == 404
        assert client.post(f"/api/v1/simulations/{missing}/start").status_code == 404
        assert client.post(f"/api/v1/simulations/{missing}/pause").status_code == 404
        assert client.post(f"/api/v1/simulations/{missing}/reset").status_code == 404
        assert client.get(f"/api/v1/reports/simulation/{missing}").status_code == 404
        assert client.get(f"/api/v1/reports/client/{missing}").status_code == 404
