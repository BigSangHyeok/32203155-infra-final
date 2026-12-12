"""Exercise real SQL transactions through Flask's HTTPS test client."""
import os
import secrets
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from server import app, pool  # noqa: E402

app.testing = True
app.config["PREFERRED_URL_SCHEME"] = "https"
with pool.connection() as db:
    grants = db.execute("""
        SELECT current_user AS role,
               has_column_privilege('members', 'organizer', 'INSERT') AS grant_on_insert,
               has_column_privilege('members', 'organizer', 'UPDATE') AS grant_on_update,
               has_table_privilege('reservations', 'DELETE') AS can_cancel,
               has_table_privilege('reservations', 'INSERT') AS can_book
    """).fetchone()
    assert grants == {"role": "booking", "grant_on_insert": False, "grant_on_update": False,
                      "can_cancel": False, "can_book": True}, grants
print("PASS booking SQL grants: reserve allowed, organizer assignment and reservation deletion denied")
owner = app.test_client()
assert owner.get("/").status_code == 200
assert owner.get("/ready").status_code == 200
assert owner.post("/api/login", json={"username": "organizer", "password": os.environ["ORGANIZER_PASSWORD"]}).status_code == 200
now = datetime.now(timezone.utc)
event = {"title": "한 자리 행사", "unit": "학과", "capacity": 1, "audience": "테스트학과",
         "opens_at": (now - timedelta(hours=1)).isoformat(), "closes_at": (now + timedelta(days=1)).isoformat(),
         "event_date": (now + timedelta(days=2)).date().isoformat()}
created = owner.post("/api/events", json=event)
assert created.status_code == 201
event_id = created.json["id"]
assert owner.put(f"/api/events/{event_id}", json=event).status_code == 200
assert owner.get(f"/api/events/{event_id}").headers["X-Cache"] == "MISS"
assert owner.get(f"/api/events/{event_id}").headers["X-Cache"] == "HIT"
assert any(e["id"] == event_id for e in owner.get("/api/events?unit=학과").json)
clients = [app.test_client() for _ in range(2)]
for client in clients:
    assert client.post("/api/register", json={"username": secrets.token_hex(8), "password": secrets.token_urlsafe(20),
                                              "department": "테스트학과"}).status_code == 201
    assert client.post("/api/events", json=event).status_code == 403
    assert client.put(f"/api/events/{event_id}", json=event).status_code == 403
url = f"/api/events/{event_id}/reserve"
guest = app.test_client()
assert guest.get("/api/me/reservations").status_code == 401
assert guest.post(url, json={}).status_code == 401
assert guest.post("/api/events", json=event).status_code == 401
assert guest.post(url, data="non-json").status_code == 415
signed_up = guest.post("/api/register", json={"username": secrets.token_hex(8), "password": secrets.token_urlsafe(20),
                                              "department": "다른학과", "organizer": True})
assert signed_up.status_code == 201 and signed_up.json["organizer"] is False
cookie = signed_up.headers["Set-Cookie"]
assert all(flag in cookie for flag in ("Secure", "HttpOnly", "SameSite=Strict"))
assert guest.post(url, json={}).status_code == 403
assert guest.post("/api/logout", json={}).status_code == 200
guest.set_cookie("session", cookie.split(";", 1)[0].split("=", 1)[1])
assert guest.get("/api/me/reservations").status_code == 401
print("PASS access: anonymous 401, other department 403, cookie flags and session revocation")
with ThreadPoolExecutor(max_workers=2) as executor:
    result = list(executor.map(lambda client: client.post(url, json={}).status_code, clients))
assert sorted(result) == [201, 409], result
winner, other = clients[result.index(201)], clients[result.index(409)]
assert winner.post(url, json={}).status_code == 200
assert winner.get("/api/me/reservations").json == [{"id": event_id, "title": event["title"]}]
assert other.get("/api/me/reservations").json == []
assert owner.get(f"/api/events/{event_id}/availability").json["remaining"] == 0
print("PASS service: web, auth, organizer CRUD (create/update), cache, permissions, last seat, retry and isolation")
