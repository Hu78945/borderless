from .conftest import ADMIN


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_login_rejects_wrong_password_and_unknown_user(client):
    for body in ({"email": ADMIN, "password": "wrong"}, {"email": "nobody@x.example", "password": "x"}):
        assert (await client.post("/auth/login", json=body)).status_code == 401


async def test_login_is_case_insensitive_on_email(client):
    r = await client.post("/auth/login", json={"email": ADMIN.upper(), "password": "demo-password"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
