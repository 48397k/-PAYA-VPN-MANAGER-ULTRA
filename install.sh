
#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="/opt/paya-vpn-manager"
DATA_DIR="/var/lib/paya-vpn-manager"
BACKUP_DIR="/var/backups/paya-vpn-manager"
ENV_FILE="/etc/paya-vpn-manager.env"
SERVICE_FILE="/etc/systemd/system/paya-vpn-manager.service"
CERT_DIR="/etc/paya-vpn-manager"

if [[ $EUID -ne 0 ]]; then
    echo "ERROR: Run as root."
    exit 1
fi

source /etc/os-release

if [[ "$ID" != "ubuntu" ]]; then
    echo "ERROR: Ubuntu required."
    exit 1
fi

echo "======================================"
echo "     PAYA VPN MANAGER ULTRA"
echo "======================================"

echo
echo "Checking existing sing-box..."

command -v sing-box >/dev/null || {
    echo "ERROR: sing-box is not installed."
    exit 1
}

sing-box version

read -rp "Service name [sing-box]: " SERVICE_NAME
SERVICE_NAME="${SERVICE_NAME:-sing-box}"

systemctl cat "$SERVICE_NAME" >/dev/null 2>&1 || {
    echo "ERROR: Service not found."
    exit 1
}

read -rp "Config path [/etc/sing-box/config.json]: " CONFIG_FILE
CONFIG_FILE="${CONFIG_FILE:-/etc/sing-box/config.json}"

if [[ ! -f "$CONFIG_FILE" ]]; then
    echo "ERROR: Config file not found."
    exit 1
fi

sing-box check -c "$CONFIG_FILE"

read -rp "Public VPS IPv4: " PUBLIC_IP

python3 - "$PUBLIC_IP" <<'PY'
import ipaddress
import sys
ipaddress.IPv4Address(sys.argv[1])
PY

read -rp "Panel port [2053]: " PANEL_PORT
PANEL_PORT="${PANEL_PORT:-2053}"

if ! [[ "$PANEL_PORT" =~ ^[0-9]+$ ]] ||
   (( PANEL_PORT < 1024 || PANEL_PORT > 65535 )); then
    echo "ERROR: Invalid port."
    exit 1
fi

read -rp "Panel path [/paya-vpn]: " PANEL_PATH
PANEL_PATH="${PANEL_PATH:-/paya-vpn}"

if [[ ! "$PANEL_PATH" =~ ^/[a-zA-Z0-9/_-]+$ ]] ||
   [[ "$PANEL_PATH" == "/" ]] ||
   [[ "$PANEL_PATH" == *"//"* ]] ||
   [[ "$PANEL_PATH" == *"/../"* ]]; then
    echo "ERROR: Invalid panel path."
    exit 1
fi

PANEL_PATH="${PANEL_PATH%/}"

read -rp "Admin username [paya]: " ADMIN_USERNAME
ADMIN_USERNAME="${ADMIN_USERNAME:-paya}"

if ! [[ "$ADMIN_USERNAME" =~ ^[a-zA-Z0-9_.-]{3,32}$ ]]; then
    echo "ERROR: Invalid username."
    exit 1
fi

read -rsp "Admin password (minimum 14 chars): " ADMIN_PASSWORD
echo

if (( ${#ADMIN_PASSWORD} < 14 )); then
    echo "ERROR: Password too short."
    exit 1
fi

read -rsp "Confirm password: " ADMIN_PASSWORD2
echo

if [[ "$ADMIN_PASSWORD" != "$ADMIN_PASSWORD2" ]]; then
    echo "ERROR: Passwords do not match."
    exit 1
fi

echo
echo "Installing dependencies..."

export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y python3 python3-venv python3-pip openssl ufw

echo "Creating directories..."

install -d -m 755 "$APP_DIR"
install -d -m 700 "$DATA_DIR"
install -d -m 700 "$BACKUP_DIR"
install -d -m 700 "$CERT_DIR"

for file in app.py index.html style.css app.js database.sql requirements.txt; do
    if [[ ! -f "$APP_DIR/$file" ]]; then
        echo "ERROR: Missing file: $APP_DIR/$file"
        exit 1
    fi
done

echo "Validating existing configuration..."

sing-box check -c "$CONFIG_FILE"

echo "Creating Python environment..."

python3 -m venv "$APP_DIR/venv"

"$APP_DIR/venv/bin/pip" install --upgrade pip
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt"

echo "Creating HTTPS certificate..."

openssl req -x509 -nodes \
    -newkey rsa:3072 \
    -keyout "$CERT_DIR/server.key" \
    -out "$CERT_DIR/server.crt" \
    -days 365 \
    -subj "/CN=$PUBLIC_IP" \
    -addext "subjectAltName=IP:$PUBLIC_IP"

chmod 600 "$CERT_DIR/server.key"
chmod 644 "$CERT_DIR/server.crt"

echo "Generating application secret..."

SESSION_SECRET="$(openssl rand -hex 48)"

echo "Writing environment file..."

umask 077

cat > "$ENV_FILE" <<EOF
PANEL_PORT=$PANEL_PORT
PANEL_PATH=$PANEL_PATH
PUBLIC_IP=$PUBLIC_IP
SESSION_SECRET=$SESSION_SECRET
SINGBOX_CONFIG=$CONFIG_FILE
SINGBOX_SERVICE=$SERVICE_NAME
PAYA_DB=$DATA_DIR/database.db
EOF

chmod 600 "$ENV_FILE"

echo "Initializing database..."

export PAYA_DB="$DATA_DIR/database.db"
export ADMIN_USERNAME ADMIN_PASSWORD

"$APP_DIR/venv/bin/python" <<'PY'
import os
import sqlite3

from werkzeug.security import generate_password_hash

database = os.environ["PAYA_DB"]

connection = sqlite3.connect(database)

with open(
    "/opt/paya-vpn-manager/database.sql",
    encoding="utf-8"
) as file:
    connection.executescript(file.read())

username = os.environ["ADMIN_USERNAME"]
password = os.environ["ADMIN_PASSWORD"]

existing = connection.execute(
    "SELECT id FROM admins WHERE username=?",
    (username,)
).fetchone()

if existing:
    connection.execute(
        """
        UPDATE admins
        SET password_hash=?
        WHERE username=?
        """,
        (generate_password_hash(password), username)
    )
else:
    connection.execute(
        """
        INSERT INTO admins(username, password_hash)
        VALUES (?, ?)
        """,
        (username, generate_password_hash(password))
    )

connection.commit()
connection.close()

print("Administrator account configured.")
PY

unset ADMIN_PASSWORD ADMIN_PASSWORD2

echo "Preparing systemd service..."

CONFIG_PARENT="$(dirname "$CONFIG_FILE")"

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=PAYA VPN Manager ULTRA
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=$APP_DIR
EnvironmentFile=$ENV_FILE

ExecStart=$APP_DIR/venv/bin/gunicorn \
    --workers 2 \
    --threads 4 \
    --timeout 60 \
    --bind 0.0.0.0:$PANEL_PORT \
    --certfile $CERT_DIR/server.crt \
    --keyfile $CERT_DIR/server.key \
    app:app

Restart=always
RestartSec=5
UMask=0077

NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=full

ReadWritePaths=$DATA_DIR
ReadWritePaths=$BACKUP_DIR
ReadWritePaths=$CONFIG_PARENT
ReadWritePaths=$APP_DIR

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable paya-vpn-manager

echo "Configuring firewall..."

ufw allow "$PANEL_PORT/tcp"

echo "Starting panel..."

systemctl restart paya-vpn-manager

sleep 3

if ! systemctl is-active --quiet paya-vpn-manager; then
    echo "ERROR: Installation failed."
    journalctl -u paya-vpn-manager -n 50 --no-pager
    exit 1
fi

echo
echo "======================================"
echo "      INSTALLATION SUCCESSFUL"
echo "======================================"

echo "Panel:"
echo "https://$PUBLIC_IP:$PANEL_PORT$PANEL_PATH/"

echo
echo "Username: $ADMIN_USERNAME"
echo "Password: [the password you entered]"

echo
echo "Service:"
echo "systemctl status paya-vpn-manager"

echo
echo "Logs:"
echo "journalctl -u paya-vpn-manager -f"

echo
echo "Certificate: $CERT_DIR/server.crt"
echo "Config: $CONFIG_FILE"
echo
echo "IMPORTANT: Certificate is self-signed."
echo "Restrict access to trusted IP addresses."
