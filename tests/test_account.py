import base64

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import accounts
from backend.database.session import init_db


@pytest.fixture()
def client(tmp_path):
    init_db(f"sqlite:///{tmp_path}/t.db")
    app = FastAPI(); app.include_router(accounts.router)
    return TestClient(app)


GOOD = dict(full_name="Maria K", phone="98765 43210", vehicle_number="tn 01-ab 1234", license_number="tn07 20110012345",
            ec_name="Mother", ec_phone="+91 91234-56789", ec_email="m@x.com", blood_group="O+")


def test_profile_validation_and_normalising(client):
    assert client.get("/api/account/me").json()["full_name"] == ""
    assert client.put("/api/account/me", json={"full_name": "M"}).status_code == 400
    u = client.put("/api/account/me", json=GOOD).json()
    assert u["phone"] == "+919876543210" and u["vehicle_number"] == "TN01AB1234" and u["license_number"] == "TN0720110012345"
    assert client.put("/api/account/me", json=dict(GOOD, ec_phone="9876543210")).status_code == 400


def test_documents_roundtrip_and_replace(client):
    client.put("/api/account/me", json=GOOD)
    du = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8x").decode()
    d1 = client.post("/api/account/docs", json={"kind": "rc_book", "data_url": du}).json()["id"]
    d2 = client.post("/api/account/docs", json={"kind": "rc_book", "data_url": du}).json()["id"]
    assert [d["id"] for d in client.get("/api/account/docs").json()] == [d2]
    r = client.get(f"/api/account/docs/{d2}/file?download=1")
    assert r.content.startswith(b"\xff\xd8") and "attachment" in r.headers["content-disposition"]
    assert client.delete(f"/api/account/docs/{d2}").status_code == 200


def test_emergency_simulated_and_no_contact(client):
    assert client.post("/api/account/emergency", json={"reason": "t"}).status_code == 400
    client.put("/api/account/me", json=GOOD)
    r = client.post("/api/account/emergency", json={"reason": "t", "simulated": True}).json()
    assert r["sent"] and r["results"][0]["channel"] == "simulation"
    assert len(client.get("/api/account/emergency/log").json()) == 1
