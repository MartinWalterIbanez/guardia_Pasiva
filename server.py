from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from http import cookies
import hashlib
import json
import os
import secrets
import sqlite3
from urllib.parse import urlparse


ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(ROOT, "guardias.db")
HOST = "0.0.0.0"
PORT = 8080
ADMIN_USER = os.environ.get("GUARDIAS_USER", "admin")
ADMIN_PASS = os.environ.get("GUARDIAS_PASS", "admin123")


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        create table if not exists app_state (
            key text primary key,
            value text not null
        )
        """
    )
    conn.execute(
        """
        create table if not exists app_state_history (
            id integer primary key autoincrement,
            key text not null,
            value text not null,
            action text not null,
            created_at text not null default (datetime('now', 'localtime'))
        )
        """
    )
    conn.execute(
        """
        create table if not exists sessions (
            token text primary key,
            user_id integer,
            created_at text not null default (datetime('now', 'localtime'))
        )
        """
    )
    session_columns = {row["name"] for row in conn.execute("pragma table_info(sessions)").fetchall()}
    if "user_id" not in session_columns:
        conn.execute("alter table sessions add column user_id integer")
    conn.execute(
        """
        create table if not exists users (
            id integer primary key autoincrement,
            first_name text not null,
            last_name text not null,
            email text not null,
            dni text not null unique,
            password_hash text not null,
            is_admin integer not null default 0,
            active integer not null default 1,
            created_at text not null default (datetime('now', 'localtime'))
        )
        """
    )
    conn.commit()
    ensure_default_admin(conn)
    return conn


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password, stored):
    try:
        algorithm, salt, digest = stored.split("$", 2)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    return secrets.compare_digest(hash_password(password, salt), stored)


def ensure_default_admin(conn):
    count = conn.execute("select count(*) as total from users").fetchone()["total"]
    if count:
        return
    conn.execute(
        """
        insert into users(first_name, last_name, email, dni, password_hash, is_admin, active)
        values(?, ?, ?, ?, ?, 1, 1)
        """,
        ("Administrador", "Sistema", "admin@example.local", ADMIN_USER, hash_password(ADMIN_PASS)),
    )
    conn.commit()


def get_state(key, fallback):
    with db() as conn:
        row = conn.execute("select value from app_state where key = ?", (key,)).fetchone()
    if not row:
        return fallback
    try:
        return json.loads(row["value"])
    except json.JSONDecodeError:
        return fallback


def set_state(key, value):
    with db() as conn:
        previous = conn.execute("select value from app_state where key = ?", (key,)).fetchone()
        if previous:
            conn.execute(
                "insert into app_state_history(key, value, action) values(?, ?, ?)",
                (key, previous["value"], "before_update"),
            )
        conn.execute(
            "insert into app_state(key, value) values(?, ?) "
            "on conflict(key) do update set value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )
        conn.commit()


def delete_state(key):
    with db() as conn:
        previous = conn.execute("select value from app_state where key = ?", (key,)).fetchone()
        if previous:
            conn.execute(
                "insert into app_state_history(key, value, action) values(?, ?, ?)",
                (key, previous["value"], "before_delete"),
            )
        conn.execute("delete from app_state where key = ?", (key,))
        conn.commit()


def public_user(row):
    return {
        "id": row["id"],
        "firstName": row["first_name"],
        "lastName": row["last_name"],
        "email": row["email"],
        "dni": row["dni"],
        "isAdmin": bool(row["is_admin"]),
        "active": bool(row["active"]),
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not length:
            return None
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def session_token(self):
        raw = self.headers.get("Cookie", "")
        jar = cookies.SimpleCookie()
        jar.load(raw)
        if "guardias_session" not in jar:
            return None
        return jar["guardias_session"].value

    def is_authenticated(self):
        return self.current_user() is not None

    def current_user(self):
        token = self.session_token()
        if not token:
            return None
        with db() as conn:
            row = conn.execute(
                """
                select u.*
                from sessions s
                join users u on u.id = s.user_id
                where s.token = ? and u.active = 1
                """,
                (token,),
            ).fetchone()
        return row

    def is_admin(self):
        user = self.current_user()
        return bool(user and user["is_admin"])

    def require_auth(self):
        if self.is_authenticated():
            return True
        self.send_json(401, {"error": "unauthorized"})
        return False

    def require_admin(self):
        if self.is_admin():
            return True
        self.send_json(403, {"error": "forbidden"})
        return False

    def create_session(self, user_id):
        token = secrets.token_urlsafe(32)
        with db() as conn:
            conn.execute("insert into sessions(token, user_id) values(?, ?)", (token, user_id))
            conn.commit()
        return token

    def delete_session(self):
        token = self.session_token()
        if token:
            with db() as conn:
                conn.execute("delete from sessions where token = ?", (token,))
                conn.commit()

    def state_key(self):
        path = urlparse(self.path).path
        if path == "/api/agents":
            return "guardias-pasivas-agentes", []
        if path == "/api/schedule":
            return "guardias-pasivas-diagrama", None
        return None, None

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/index.html", "/agentes.html", "/usuarios.html", "/"):
            if not self.is_authenticated():
                self.send_response(302)
                self.send_header("Location", "/login.html")
                self.end_headers()
                return
            if path == "/usuarios.html" and not self.is_admin():
                self.send_error(403)
                return
        if path == "/api/session":
            user = self.current_user()
            self.send_json(200, {"authenticated": bool(user), "user": public_user(user) if user else None})
            return
        if path == "/api/users":
            if not self.require_admin():
                return
            with db() as conn:
                users = conn.execute("select * from users order by last_name, first_name").fetchall()
            self.send_json(200, [public_user(user) for user in users])
            return
        key, fallback = self.state_key()
        if key:
            self.send_json(200, get_state(key, fallback))
            return
        super().do_GET()

    def do_PUT(self):
        if not self.require_auth():
            return
        key, _fallback = self.state_key()
        if not key:
            self.send_error(404)
            return
        set_state(key, self.read_json())
        self.send_json(200, {"ok": True})

    def do_DELETE(self):
        if not self.require_auth():
            return
        key, _fallback = self.state_key()
        if not key:
            self.send_error(404)
            return
        delete_state(key)
        self.send_json(200, {"ok": True})

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/login":
            payload = self.read_json() or {}
            dni = str(payload.get("username", "")).strip()
            password = payload.get("password", "")
            with db() as conn:
                user = conn.execute("select * from users where dni = ? and active = 1", (dni,)).fetchone()
            if user and verify_password(password, user["password_hash"]):
                token = self.create_session(user["id"])
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Set-Cookie", f"guardias_session={token}; HttpOnly; SameSite=Lax; Path=/")
                body = b'{"ok": true}'
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_json(401, {"error": "invalid_credentials"})
            return
        if path == "/api/users":
            if not self.require_admin():
                return
            payload = self.read_json() or {}
            password = payload.get("password") or ""
            if not password:
                self.send_json(400, {"error": "password_required"})
                return
            try:
                with db() as conn:
                    conn.execute(
                        """
                        insert into users(first_name, last_name, email, dni, password_hash, is_admin, active)
                        values(?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            payload.get("firstName", "").strip(),
                            payload.get("lastName", "").strip(),
                            payload.get("email", "").strip(),
                            str(payload.get("dni", "")).strip(),
                            hash_password(password),
                            1 if payload.get("isAdmin") else 0,
                            1 if payload.get("active", True) else 0,
                        ),
                    )
                    conn.commit()
            except sqlite3.IntegrityError:
                self.send_json(409, {"error": "dni_exists"})
                return
            self.send_json(201, {"ok": True})
            return
        if path == "/api/logout":
            self.delete_session()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Set-Cookie", "guardias_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
            body = b'{"ok": true}'
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_PATCH(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/users/"):
            self.send_error(404)
            return
        if not self.require_admin():
            return
        user_id = path.rsplit("/", 1)[-1]
        payload = self.read_json() or {}
        fields = [
            "first_name = ?",
            "last_name = ?",
            "email = ?",
            "dni = ?",
            "is_admin = ?",
            "active = ?",
        ]
        values = [
            payload.get("firstName", "").strip(),
            payload.get("lastName", "").strip(),
            payload.get("email", "").strip(),
            str(payload.get("dni", "")).strip(),
            1 if payload.get("isAdmin") else 0,
            1 if payload.get("active", True) else 0,
        ]
        if payload.get("password"):
            fields.append("password_hash = ?")
            values.append(hash_password(payload["password"]))
        values.append(user_id)
        try:
            with db() as conn:
                conn.execute(f"update users set {', '.join(fields)} where id = ?", values)
                conn.commit()
        except sqlite3.IntegrityError:
            self.send_json(409, {"error": "dni_exists"})
            return
        self.send_json(200, {"ok": True})


if __name__ == "__main__":
    db().close()
    print(f"Servidor iniciado en http://localhost:{PORT}")
    print(f"En otra PC de la red, abrir: http://IP-DE-ESTA-PC:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
