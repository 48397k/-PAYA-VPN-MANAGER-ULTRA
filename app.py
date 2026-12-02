
import os
import json
import uuid
import time
import shutil
import sqlite3
import secrets
import threading
import subprocess
import ipaddress

from pathlib import Path
from datetime import datetime
from functools import wraps
from urllib.parse import quote

import psutil

from flask import (
    Flask, Blueprint, request, jsonify,
    session, render_template_string,
    send_file, abort
)

from werkzeug.security import check_password_hash


# ==========================================
# CONFIGURATION
# ==========================================

APP_DIR = Path(__file__).resolve().parent

DB_PATH = Path(os.environ.get(
    "PAYA_DB",
    "/var/lib/paya-vpn-manager/database.db"
))

CONFIG_FILE = Path(os.environ.get(
    "SINGBOX_CONFIG",
    "/etc/sing-box/config.json"
))

SERVICE_NAME = os.environ.get(
    "SINGBOX_SERVICE",
    "sing-box"
)

BASE_PATH = os.environ.get(
    "PANEL_PATH",
    "/paya-vpn"
).rstrip("/")

PORT = int(os.environ.get("PANEL_PORT", "2053"))

PUBLIC_IP = os.environ.get("PUBLIC_IP", "")

SESSION_SECRET = os.environ.get("SESSION_SECRET", "")

if len(SESSION_SECRET) < 32:
    raise RuntimeError("SESSION_SECRET is invalid")

if not BASE_PATH.startswith("/") or BASE_PATH == "/":
    raise RuntimeError("Invalid PANEL_PATH")

if not 1024 <= PORT <= 65535:
    raise RuntimeError("Invalid PANEL_PORT")

app = Flask(__name__)

app.secret_key = SESSION_SECRET

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=True,
    PERMANENT_SESSION_LIFETIME=3600,
    MAX_CONTENT_LENGTH=64 * 1024
)

bp = Blueprint("paya", __name__, url_prefix=BASE_PATH)

CONFIG_LOCK = threading.RLock()
LOGIN_LOCK = threading.Lock()
LOGIN_ATTEMPTS = {}


# ==========================================
# DATABASE
# ==========================================

def get_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    db = sqlite3.connect(
        DB_PATH,
        timeout=15
    )

    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")

    return db


def init_database():
    with get_db() as db:
        db.executescript(
            (APP_DIR / "database.sql").read_text(
                encoding="utf-8"
            )
        )


def log_action(action, details=""):
    with get_db() as db:
        db.execute(
            """
            INSERT INTO activity_logs(action, details)
            VALUES (?, ?)
            """,
            (action, str(details)[:500])
        )


def count_users():
    with get_db() as db:
        return db.execute(
            "SELECT COUNT(*) FROM vpn_users"
        ).fetchone()[0]


# ==========================================
# AUTHENTICATION
# ==========================================

def require_login(func):
    @wraps(func)
    def wrapper(*args, **kwargs):

        if not session.get("admin_id"):
            return jsonify(error="Unauthorized"), 401

        if request.method in (
            "POST", "DELETE", "PUT", "PATCH"
        ):
            token = request.headers.get(
                "X-CSRF-Token", ""
            )

            if not secrets.compare_digest(
                token,
                session.get("csrf_token", "")
            ):
                return jsonify(
                    error="Invalid CSRF token"
                ), 403

        return func(*args, **kwargs)

    return wrapper


def login_throttled():
    address = request.remote_addr or "unknown"
    now = time.time()

    with LOGIN_LOCK:

        attempts = [
            t for t in LOGIN_ATTEMPTS.get(address, [])
            if now - t < 300
        ]

        LOGIN_ATTEMPTS[address] = attempts

        return len(attempts) >= 5


def record_failed_login():
    address = request.remote_addr or "unknown"

    with LOGIN_LOCK:
        LOGIN_ATTEMPTS.setdefault(
            address, []
        ).append(time.time())


@bp.post("/api/login")
def login():

    if login_throttled():
        return jsonify(
            error="Too many attempts. Try again later."
        ), 429

    data = request.get_json(silent=True) or {}

    username = str(data.get("username", ""))
    password = str(data.get("password", ""))

    with get_db() as db:
        admin = db.execute(
            "SELECT * FROM admins WHERE username=?",
            (username,)
        ).fetchone()

    if not admin or not check_password_hash(
        admin["password_hash"],
        password
    ):
        record_failed_login()

        return jsonify(
            error="Invalid username or password"
        ), 401

    session.clear()
    session.permanent = True

    session["admin_id"] = admin["id"]
    session["username"] = admin["username"]
    session["csrf_token"] = secrets.token_urlsafe(32)

    with LOGIN_LOCK:
        LOGIN_ATTEMPTS.pop(
            request.remote_addr or "unknown",
            None
        )

    log_action("admin_login", username)

    return jsonify(
        success=True,
        csrf_token=session["csrf_token"]
    )


@bp.get("/api/session")
@require_login
def session_info():

    return jsonify(
        username=session["username"],
        csrf_token=session["csrf_token"]
    )


@bp.post("/api/logout")
@require_login
def logout():

    log_action(
        "admin_logout",
        session.get("username", "")
    )

    session.clear()

    return jsonify(success=True)


# ==========================================
# SING-BOX HELPERS
# ==========================================

def get_binary():

    binary = shutil.which("sing-box")

    if not binary:
        raise RuntimeError("sing-box binary not found")

    return binary


def load_config():

    if not CONFIG_FILE.is_file():
        raise RuntimeError(
            f"Config not found: {CONFIG_FILE}"
        )

    with CONFIG_FILE.open(
        "r",
        encoding="utf-8"
    ) as file:

        config = json.load(file)

    if not isinstance(config, dict):
        raise RuntimeError("Invalid configuration")

    return config


def check_config(path):

    result = subprocess.run(
        [
            get_binary(),
            "check",
            "-c",
            str(path)
        ],
        capture_output=True,
        text=True,
        timeout=30
    )

    if result.returncode != 0:
        raise RuntimeError(
            (
                result.stderr or result.stdout
            )[-1500:]
        )


def restart_service():

    result = subprocess.run(
        [
            "systemctl",
            "restart",
            SERVICE_NAME
        ],
        capture_output=True,
        text=True,
        timeout=40
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr[-1000:]
        )

    time.sleep(1)

    status = subprocess.run(
        [
            "systemctl",
            "is-active",
            SERVICE_NAME
        ],
        capture_output=True,
        text=True,
        timeout=10
    )

    if status.returncode != 0:
        raise RuntimeError("sing-box is not active")

    if status.stdout.strip() != "active":
        raise RuntimeError("sing-box is not active")


# ==========================================
# SAFE CONFIG MODIFICATION
# ==========================================

def modify_config(mutator):

    with CONFIG_LOCK:

        original = CONFIG_FILE.read_bytes()

        config = json.loads(
            original.decode("utf-8")
        )

        mutator(config)

        backup_dir = Path(
            "/var/backups/paya-vpn-manager"
        )

        backup_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        backup = backup_dir / (
            datetime.utcnow().strftime(
                "%Y%m%d-%H%M%S-%f"
            ) + ".json"
        )

        shutil.copy2(CONFIG_FILE, backup)

        temp = CONFIG_FILE.with_name(
            CONFIG_FILE.name + ".paya-tmp"
        )

        try:

            with temp.open(
                "w",
                encoding="utf-8"
            ) as file:

                json.dump(
                    config,
                    file,
                    indent=2,
                    ensure_ascii=False
                )

                file.write("\n")

            shutil.copymode(CONFIG_FILE, temp)

            os.chown(
                temp,
                CONFIG_FILE.stat().st_uid,
                CONFIG_FILE.stat().st_gid
            )

            check_config(temp)

            os.replace(temp, CONFIG_FILE)

            try:
                restart_service()

            except Exception:

                rollback = CONFIG_FILE.with_name(
                    CONFIG_FILE.name + ".rollback"
                )

                rollback.write_bytes(original)

                shutil.copymode(
                    CONFIG_FILE,
                    rollback
                )

                os.chown(
                    rollback,
                    CONFIG_FILE.stat().st_uid,
                    CONFIG_FILE.stat().st_gid
                )

                os.replace(
                    rollback,
                    CONFIG_FILE
                )

                try:
                    restart_service()
                except Exception:
                    pass

                raise

        finally:

            if temp.exists():
                temp.unlink()

        return str(backup)


def find_inbound(config, tag):

    matches = [
        item for item in config.get("inbounds", [])
        if item.get("type") == "vless"
        and item.get("tag") == tag
    ]

    if len(matches) != 1:
        raise ValueError(
            "VLESS inbound not found or duplicated"
        )

    return matches[0]


def get_vless_inbounds():

    config = load_config()

    output = []

    for inbound in config.get("inbounds", []):

        if inbound.get("type") != "vless":
            continue

        output.append({
            "tag": inbound.get("tag", ""),
            "listen_port": inbound.get("listen_port", ""),
            "user_count": len(
                inbound.get("users", [])
            )
        })

    return output


# ==========================================
# VLESS LINK GENERATOR
# ==========================================

def build_vless_link(user, inbound):

    if not PUBLIC_IP:
        raise RuntimeError("PUBLIC_IP is not configured")

    host = inbound.get("listen")

    if not host or host in (
        "0.0.0.0",
        "::",
        "::0",
        "127.0.0.1",
        "localhost"
    ):
        host = PUBLIC_IP

    port = inbound.get("listen_port")

    if not isinstance(port, int):
        raise RuntimeError("Invalid port")

    if not 1 <= port <= 65535:
        raise RuntimeError("Invalid port")

    try:
        if ipaddress.ip_address(host).version == 6:
            host = f"[{host}]"
    except ValueError:
        pass

    params = ["encryption=none"]

    if user.get("flow"):
        params.append(
            "flow=" + quote(user["flow"])
        )

    transport = inbound.get("transport", {})
    transport_type = transport.get("type", "tcp")

    params.append(
        "type=" + quote(transport_type)
    )

    if transport_type == "ws":

        ws = transport.get("ws", {})

        if ws.get("path"):
            params.append(
                "path=" + quote(ws["path"])
            )

        headers = ws.get("headers", {})

        if headers.get("Host"):
            params.append(
                "host=" + quote(headers["Host"])
            )

    tls = inbound.get("tls", {})
    reality = tls.get("reality", {})

    if reality.get("enabled"):

        params.append("security=reality")

        reality_options = reality.get("reality", reality)

        public_key = reality_options.get(
            "public_key"
        )

        short_ids = reality_options.get(
            "short_id",
            []
        )

        if public_key:
            params.append(
                "pbk=" + quote(public_key)
            )

        if short_ids:
            params.append(
                "sid=" + quote(short_ids[0])
            )

        params.append("fp=chrome")

    elif tls.get("enabled"):

        params.append("security=tls")

        if tls.get("server_name"):
            params.append(
                "sni=" + quote(tls["server_name"])
            )

        if tls.get("alpn"):
            params.append(
                "alpn=" + quote(
                    ",".join(tls["alpn"])
                )
            )

    query = "&".join(params)

    return (
        f"vless://{user['uuid']}@{host}:{port}"
        f"?{query}#{quote(user['username'])}"
    )


# ==========================================
# MAIN PAGE
# ==========================================

@bp.get("/")
def index():

    return render_template_string(
        (APP_DIR / "index.html").read_text(
            encoding="utf-8"
        ),
        base_path=BASE_PATH
    )


@bp.get("/style.css")
def stylesheet():
    return send_file(APP_DIR / "style.css")


@bp.get("/app.js")
def javascript():
    return send_file(APP_DIR / "app.js")


# ==========================================
# STATUS API
# ==========================================

@bp.get("/api/status")
@require_login
def status():

    memory = psutil.virtual_memory()
    disk = shutil.disk_usage("/")

    service = subprocess.run(
        [
            "systemctl",
            "is-active",
            SERVICE_NAME
        ],
        capture_output=True,
        text=True,
        timeout=10
    )

    state = service.stdout.strip()

    try:
        load_config()
        message = "Configuration loaded successfully."
    except Exception as error:
        message = str(error)

    return jsonify({

        "engine_status": state,

        "user_count": count_users(),

        "cpu": round(
            psutil.cpu_percent(interval=0.2),
            1
        ),

        "ram": round(memory.percent, 1),

        "os": (
            os.uname().sysname
            + " "
            + os.uname().release
        ),

        "public_ip": PUBLIC_IP,

        "disk_used": (
            str(round(disk.used / 1024**3, 2))
            + " GB"
        ),

        "disk_total": (
            str(round(disk.total / 1024**3, 2))
            + " GB"
        ),

        "message": message

    })


# ==========================================
# INBOUND API
# ==========================================

@bp.get("/api/inbounds")
@require_login
def inbounds():

    return jsonify(
        inbounds=get_vless_inbounds()
    )


# ==========================================
# USERS API
# ==========================================

@bp.get("/api/users")
@require_login
def users():

    with get_db() as db:

        rows = db.execute(
            """
            SELECT *
            FROM vpn_users
            ORDER BY id DESC
            """
        ).fetchall()

    config = load_config()

    inbound_map = {
        x.get("tag"): x
        for x in config.get("inbounds", [])
        if x.get("type") == "vless"
    }

    output = []

    for row in rows:

        user = dict(row)

        inbound = inbound_map.get(
            user["inbound_tag"]
        )

        user["vless_link"] = (
            build_vless_link(user, inbound)
            if inbound else ""
        )

        output.append(user)

    return jsonify(users=output)


@bp.post("/api/users")
@require_login
def create_user():

    data = request.get_json(silent=True) or {}

    username = str(
        data.get("username", "")
    ).strip()

    inbound_tag = str(
        data.get("inbound_tag", "")
    ).strip()

    flow = str(
        data.get("flow", "")
    ).strip()

    if not username or len(username) > 64:
        return jsonify(
            error="Invalid username"
        ), 400

    if any(ord(c) < 32 for c in username):
        return jsonify(
            error="Invalid username characters"
        ), 400

    try:

        limit = float(
            data.get("traffic_limit_gb", 0)
        )

        if limit < 0 or limit > 10000000:
            raise ValueError()

    except (ValueError, TypeError):

        return jsonify(
            error="Invalid traffic limit"
        ), 400

    if flow not in (
        "",
        "xtls-rprx-vision"
    ):

        return jsonify(
            error="Invalid flow"
        ), 400

    try:

        expiry = data.get("expires_at")

        if expiry:
            expiry = datetime.strptime(
                expiry,
                "%Y-%m-%d"
            ).strftime("%Y-%m-%d")

    except (ValueError, TypeError):

        return jsonify(
            error="Invalid expiration date"
        ), 400

    new_uuid = str(uuid.uuid4())

    try:

        config = load_config()

        inbound = find_inbound(
            config,
            inbound_tag
        )

        tls = inbound.get("tls", {})

        if flow and not tls.get("enabled"):
            return jsonify(
                error="Vision requires compatible TLS/Reality configuration"
            ), 400

        def add_to_config(current):

            target = find_inbound(
                current,
                inbound_tag
            )

            target.setdefault("users", [])

            if any(
                item.get("name") == username
                or item.get("uuid") == new_uuid
                for item in target["users"]
            ):

                raise ValueError(
                    "Duplicate username or UUID"
                )

            new_user = {
                "name": username,
                "uuid": new_uuid
            }

            if flow:
                new_user["flow"] = flow

            target["users"].append(new_user)

        backup = modify_config(
            add_to_config
        )

        try:

            with get_db() as db:

                db.execute(
                    """
                    INSERT INTO vpn_users
                    (
                        username,
                        uuid,
                        inbound_tag,
                        protocol,
                        flow,
                        traffic_limit_gb,
                        expires_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        username,
                        new_uuid,
                        inbound_tag,
                        "vless",
                        flow,
                        limit,
                        expiry
                    )
                )

        except Exception:

            def rollback_add(current):

                target = find_inbound(
                    current,
                    inbound_tag
                )

                target["users"] = [
                    item for item in target.get("users", [])
                    if item.get("uuid") != new_uuid
                ]

            modify_config(rollback_add)

            raise

        user = {
            "username": username,
            "uuid": new_uuid,
            "flow": flow
        }

        link = build_vless_link(
            user,
            inbound
        )

        log_action(
            "create_user",
            f"{username} | {inbound_tag} | {backup}"
        )

        return jsonify(
            success=True,
            user={
                **user,
                "inbound_tag": inbound_tag,
                "vless_link": link
            }
        ), 201

    except Exception as error:

        return jsonify(
            error=str(error)
        ), 400


@bp.delete("/api/users/<user_uuid>")
@require_login
def remove_user(user_uuid):

    try:
        user_uuid = str(
            uuid.UUID(user_uuid)
        )
    except ValueError:

        return jsonify(
            error="Invalid UUID"
        ), 400

    with get_db() as db:

        user = db.execute(
            """
            SELECT *
            FROM vpn_users
            WHERE uuid=?
            """,
            (user_uuid,)
        ).fetchone()

    if not user:

        return jsonify(
            error="User not found"
        ), 404

    try:

        def remove_from_config(config):

            target = find_inbound(
                config,
                user["inbound_tag"]
            )

            matches = [
                item for item in target.get("users", [])
                if item.get("uuid") == user_uuid
            ]

            if len(matches) != 1:
                raise ValueError(
                    "User not found or duplicated in config"
                )

            target["users"] = [
                item for item in target["users"]
                if item.get("uuid") != user_uuid
            ]

        backup = modify_config(
            remove_from_config
        )

        with get_db() as db:

            db.execute(
                "DELETE FROM vpn_users WHERE uuid=?",
                (user_uuid,)
            )

        log_action(
            "delete_user",
            f"{user['username']} | {backup}"
        )

        return jsonify(success=True)

    except Exception as error:

        return jsonify(
            error=str(error)
        ), 400


# ==========================================
# ENGINE API
# ==========================================

@bp.post("/api/engine/restart")
@require_login
def engine_restart():

    try:

        check_config(CONFIG_FILE)

        restart_service()

        log_action(
            "engine_restart",
            SERVICE_NAME
        )

        return jsonify(success=True)

    except Exception as error:

        return jsonify(
            error=str(error)
        ), 500


# ==========================================
# SECURITY HEADERS
# ==========================================

@bp.after_request
def security_headers(response):

    response.headers["X-Content-Type-Options"] = "nosniff"

    response.headers["X-Frame-Options"] = "DENY"

    response.headers["Referrer-Policy"] = "no-referrer"

    response.headers["Cache-Control"] = "no-store"

    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "connect-src 'self'; "
        "img-src 'self' data:; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )

    return response


# ==========================================
# APPLICATION START
# ==========================================

app.register_blueprint(bp)

init_database()


if __name__ == "__main__":

    raise RuntimeError(
        "Use Gunicorn through systemd."
    )
