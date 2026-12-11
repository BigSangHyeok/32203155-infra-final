"""Exercise a disposable student reservation against the deployed HTTPS service."""
import argparse
import json
import secrets
from http.cookiejar import CookieJar
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener


def verify(base_url):
    if urlsplit(base_url).scheme != "https":
        raise ValueError("An HTTPS deployment URL is required")
    client = build_opener(HTTPCookieProcessor(CookieJar()))
    base_url = base_url.rstrip("/")

    def request(path, body=None, expected=200):
        data = None if body is None else json.dumps(body).encode()
        req = Request(base_url + path, data=data, headers={"Content-Type": "application/json"})
        with client.open(req, timeout=30) as response:
            if response.status != expected:
                raise RuntimeError(f"{path}: expected {expected}, received {response.status}")
            return json.load(response)

    if request("/ready").get("status") != "ready":
        raise RuntimeError("Database readiness check failed")
    events = request("/api/events")
    event = next(e for e in events if e["title"] == "캠퍼스 영화 상영회")
    event_id = event["id"]
    request("/api/register", {
        "username": "lab-" + secrets.token_hex(8),
        "password": secrets.token_urlsafe(24),
        "department": "실습학과",
    }, expected=201)
    reservation = f"/api/events/{event_id}/reserve"
    request(reservation, {}, expected=201)
    request(reservation, {}, expected=200)
    mine = request("/api/me/reservations")
    if mine != [{"id": event_id, "title": event["title"]}]:
        raise RuntimeError("Reservation history did not contain exactly the booked event")
    print("PASS HTTPS readiness=200 events=200 registration=201 reservation=201 retry=200 history=1")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    verify(parser.parse_args().url)
