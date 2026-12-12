import hashlib
import os
import secrets
import socket
import time
import json
import uuid
from datetime import date, datetime
from threading import Lock

from cachetools import TTLCache
from flask import Flask, abort, g, jsonify, request
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__, static_folder="dist", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 16_384
pool = ConnectionPool(min_size=1, max_size=5, timeout=4, kwargs={"row_factory": dict_row})
cache = TTLCache(maxsize=256, ttl=30)
lock = Lock()
fields = "id,title,unit,venue,audience,event_date::text,opens_at::text,closes_at::text,capacity"


@app.before_request
def require_json():
    g.started = time.monotonic()
    g.request_id = uuid.uuid4().hex
    if request.method in {"POST", "PUT"} and not request.is_json:
        abort(415)


@app.after_request
def response_headers(response):
    response.headers["X-App-Instance"] = os.environ.get("APP_INSTANCE", socket.gethostname())
    response.headers["X-Request-Id"] = g.request_id
    if request.endpoint == "static" and request.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    print(json.dumps({"request_id": g.request_id, "route": request.url_rule.rule if request.url_rule else "unknown",
                      "method": request.method, "status": response.status_code, "cache": response.headers.get("X-Cache"),
                      "elapsed_ms": round(1000 * (time.monotonic() - g.started), 2)}), flush=True)
    return response


def payload():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400)
    return data


def text_field(data, key, limit=100):
    value = data.get(key)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        abort(400)
    return value.strip()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def member(db, *, required=True):
    user = db.execute(
        "SELECT m.id,m.username,m.department,m.organizer FROM members m "
        "JOIN sessions s ON s.member_id=m.id WHERE s.digest=%s AND s.expires_at>now()",
        (digest(request.cookies.get("session", "")),),
    ).fetchone()
    if required and not user:
        abort(401)
    return user


def session_response(db, user):
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions(digest,member_id) VALUES (%s,%s)", (digest(token), user["id"]))
    response = jsonify(username=user["username"], organizer=user["organizer"])
    response.set_cookie("session", token, httponly=True, secure=True, samesite="Strict", max_age=28800)
    return response


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/me")
def current_user():
    if not request.cookies.get("session"):
        return jsonify(None)
    with pool.connection() as db:
        user = member(db, required=False)
        if user:
            return jsonify(username=user["username"], organizer=user["organizer"])
    return jsonify(None)


@app.post("/api/logout")
def logout():
    with pool.connection() as db:
        db.execute("DELETE FROM sessions WHERE digest=%s", (digest(request.cookies.get("session", "")),))
    response = jsonify(None)
    response.delete_cookie("session", secure=True, httponly=True, samesite="Strict")
    return response


@app.get("/ready")
def ready():
    with pool.connection() as db:
        db.execute("SELECT 1 FROM events LIMIT 1")
    return jsonify(status="ready")


@app.post("/api/register")
def register():
    data = payload()
    username = text_field(data, "username", 40)
    password = text_field(data, "password", 128)
    department = text_field(data, "department", 60)
    if len(password) < 10:
        abort(400)
    with pool.connection() as db:
        user = db.execute(
            "INSERT INTO members(username,password_hash,department) VALUES (%s,%s,%s) "
            "ON CONFLICT (username) DO NOTHING RETURNING id,username,organizer",
            (username, generate_password_hash(password), department),
        ).fetchone()
        return session_response(db, user or abort(409)), 201


@app.post("/api/login")
def login():
    data = payload()
    with pool.connection() as db:
        user = db.execute("SELECT * FROM members WHERE username=%s", (text_field(data, "username", 40),)).fetchone()
        password = text_field(data, "password", 128)
        if not user:
            abort(401)
        if user["organizer"]:
            valid = secrets.compare_digest(password.encode(), os.environ["ORGANIZER_PASSWORD"].encode())
        else:
            valid = check_password_hash(user["password_hash"], password)
        if not valid:
            abort(401)
        return session_response(db, user)


def cached(key, load):
    with lock:
        if key in cache:
            response = jsonify(cache[key])
            response.headers["X-Cache"] = "HIT"
            return response
    with pool.connection() as db:
        value = load(db)
    with lock:
        cache[key] = value
    response = jsonify(value)
    response.headers["X-Cache"] = "MISS"
    return response


@app.get("/api/events")
def events():
    unit, day = request.args.get("unit", ""), request.args.get("date", "")
    query = request.args.get("q", "").strip()
    order = {"date": "event_date,id", "closing": "closes_at,id", "new": "id DESC"}.get(
        request.args.get("sort", "date")
    )
    if not order or len(query) > 100:
        abort(400)
    page = request.args.get("page", default=1, type=int)
    if not 1 <= page <= 10000:
        abort(400)
    if day:
        try:
            date.fromisoformat(day)
        except ValueError:
            abort(400)
    return cached(("list", unit, day, query, order, page), lambda db: db.execute(
        f"SELECT {fields} FROM events WHERE (%s='' OR unit=%s) AND (%s='' OR event_date::text=%s) "
        f"AND strpos(lower(title),lower(%s)) > 0 ORDER BY {order} LIMIT 30 OFFSET %s",
        (unit, unit, day, day, query, (page-1)*30)
    ).fetchall())


@app.get("/api/events/<int:event_id>")
def detail(event_id):
    return cached(("detail", event_id), lambda db: db.execute(
        f"SELECT {fields} FROM events WHERE id=%s", (event_id,)
    ).fetchone() or abort(404))


@app.route("/api/events", methods=["POST"])
@app.route("/api/events/<int:event_id>", methods=["PUT"])
def save_event(event_id=None):
    data = payload()
    with pool.connection() as db:
        owner = member(db)
        if not owner["organizer"]:
            abort(403)
        try:
            day = date.fromisoformat(data["event_date"])
            opens, closes = (datetime.fromisoformat(data[k]) for k in ("opens_at", "closes_at"))
            capacity = int(data["capacity"])
            if not opens.tzinfo or not closes.tzinfo or opens >= closes or not 1 <= capacity <= 100000:
                abort(400)
        except (KeyError, ValueError, TypeError):
            abort(400)
        venue = str(data["venue"]).strip()[:100] if "venue" in data else None
        params = (text_field(data, "title"), text_field(data, "unit"), str(data.get("audience", ""))[:60],
                  day, opens, closes, capacity)
        if event_id is None:
            row = db.execute("INSERT INTO events(title,unit,audience,event_date,opens_at,closes_at,capacity,venue,owner_id) "
                             "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id", (*params, venue or "", owner["id"])).fetchone()
        else:
            row = db.execute("UPDATE events SET title=%s,unit=%s,audience=%s,event_date=%s,opens_at=%s,closes_at=%s,"
                             "capacity=%s,venue=COALESCE(%s,venue) WHERE id=%s AND owner_id=%s AND reserved<=%s RETURNING id",
                             (*params, venue, event_id, owner["id"], capacity)).fetchone()
            if not row:
                abort(409)
    with lock:
        cache.clear()
    return jsonify(row), 200 if event_id else 201


@app.post("/api/events/<int:event_id>/reserve")
def reserve(event_id):
    with pool.connection() as db:
        user = member(db)
        event = db.execute("SELECT *,now() BETWEEN opens_at AND closes_at AS open FROM events "
                           "WHERE id=%s FOR UPDATE", (event_id,)).fetchone() or abort(404)
        key = (event_id, user["id"])
        if db.execute("SELECT 1 FROM reservations WHERE event_id=%s AND student_id=%s", key).fetchone():
            return jsonify(event_id=event_id, status="confirmed")
        if event["audience"] and event["audience"] != user["department"]:
            abort(403)
        if not event["open"] or event["reserved"] >= event["capacity"]:
            return jsonify(error="접수 종료 또는 매진"), 409
        db.execute("INSERT INTO reservations(event_id,student_id) VALUES (%s,%s)", key)
        db.execute("UPDATE events SET reserved=reserved+1 WHERE id=%s", (event_id,))
    return jsonify(event_id=event_id, status="confirmed"), 201


@app.get("/api/events/<int:event_id>/availability")
def availability(event_id):
    with pool.connection() as db:
        row = db.execute("SELECT capacity-reserved AS remaining FROM events WHERE id=%s", (event_id,)).fetchone()
        return jsonify(row or abort(404))


@app.get("/api/me/reservations")
def my_reservations():
    with pool.connection() as db:
        user = member(db)
        return jsonify(db.execute("SELECT e.id,e.title FROM reservations r JOIN events e ON e.id=r.event_id "
                                  "WHERE student_id=%s ORDER BY e.id", (user["id"],)).fetchall())
