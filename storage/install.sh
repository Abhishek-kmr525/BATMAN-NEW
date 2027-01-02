#!/bin/bash
# Installs the media storage page on the Ubuntu server, or updates it. Safe to run again. See README.md.
#
#   bash storage/install.sh [PATH] [TITLE]      for example: bash storage/install.sh my-storage "My storage"
#   bash storage/install.sh --new-password
#
# It has its own Linux user without rights to anything else, its own password and its own folder (/srv/media-storage).
# The page is opened by Caddy at https://SERVER_IP/PATH/, next to the trading portal but not behind its password.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
CODE=/opt/media-storage DATA=/srv/media-storage CONF=/etc/media-storage PORT=8070
NAME=media-storage
[ "$(id -u)" != 0 ] || { echo "Run this as your normal user, not with sudo."; exit 1; }

new_password() {     # 20 characters without look-alikes, easy to type on a phone
    python3 -c "import secrets as s; print('-'.join(''.join(s.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(5)) for _ in range(4)))" |
        sudo tee $CONF/password >/dev/null
    sudo chown root:$NAME $CONF/password; sudo chmod 640 $CONF/password
}
if [ "${1:-}" = --new-password ]; then
    new_password; sudo systemctl restart $NAME
    echo "New password: sudo cat $CONF/password"; exit 0
fi

WEB="${1:-$(sudo sed -n 's/^STORE_COOKIE_PATH=\///p' $CONF/env 2>/dev/null || true)}"; WEB="${WEB:-storage}"
TITLE="${2:-$(sudo sed -n 's/^STORE_TITLE="\(.*\)"$/\1/p' $CONF/env 2>/dev/null || true)}"; TITLE="${TITLE:-Media storage}"
[[ "$WEB" =~ ^[a-z0-9-]+$ && "$WEB" != api && "$WEB" != static ]] || { echo "The path may have a-z, 0-9 and - only."; exit 1; }
[[ "$TITLE" =~ ^[A-Za-z0-9\ -]+$ ]] || { echo "The title may have letters, numbers, spaces and - only."; exit 1; }

dpkg -s python3-venv >/dev/null 2>&1 || sudo apt-get -o DPkg::Lock::Timeout=300 install -yq python3-venv >/dev/null
id $NAME >/dev/null 2>&1 || sudo useradd --system --home-dir $DATA --shell /usr/sbin/nologin $NAME
sudo install -d -m 755 $CODE $CONF
sudo install -d -m 750 -o $NAME -g $NAME $DATA
sudo test -s $CONF/password || new_password

sudo rm -rf $CODE/static
sudo cp -r "$SRC"/{app,common,local,drive}.py "$SRC/requirements.txt" "$SRC/static" $CODE/
sudo chmod -R a+rX $CODE
[ -x $CODE/.venv/bin/python ] || sudo python3 -m venv $CODE/.venv
sudo $CODE/.venv/bin/pip install -q --disable-pip-version-check -r $CODE/requirements.txt

sudo tee $CONF/env >/dev/null <<EOF
STORE_DIR=$DATA
STORE_PASSWORD_FILE=$CONF/password
STORE_COOKIE_PATH=/$WEB
STORE_TITLE="$TITLE"
EOF
# The limits keep this page from ever slowing down what else runs on the server.
# RequiresMountsFor: with a storage disk (disk.sh), never start without it and fill the system disk instead.
sudo tee /etc/systemd/system/$NAME.service >/dev/null <<EOF
[Unit]
Description=Media storage page
After=network.target
RequiresMountsFor=$DATA

[Service]
User=$NAME
EnvironmentFile=$CONF/env
WorkingDirectory=$CODE
ExecStart=$CODE/.venv/bin/gunicorn --bind 127.0.0.1:$PORT --workers 1 --threads 40 --worker-class gthread --timeout 120 --worker-tmp-dir /dev/shm app:app
Restart=always
RestartSec=3
Nice=10
CPUWeight=20
CPUQuota=50%
IOWeight=20
MemoryMax=600M
TasksMax=100
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$DATA
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectProc=invisible
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_UNIX
UMask=0027

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable -q $NAME
sudo systemctl restart $NAME
for _ in $(seq 20); do curl -fs http://127.0.0.1:$PORT/healthz >/dev/null && break; sleep 1; done
curl -fs http://127.0.0.1:$PORT/healthz >/dev/null || { echo "It did not start: journalctl -u $NAME"; exit 1; }

# public.sh puts every file of this folder into the public address
sudo install -d -m 755 /etc/caddy/extra
sudo tee /etc/caddy/extra/$NAME.caddy >/dev/null <<EOF
redir /$WEB /$WEB/
handle_path /$WEB/* {
	reverse_proxy 127.0.0.1:$PORT {
		header_up -Authorization
	}
}
EOF
echo "Media storage is running. Now open it to the internet: bash deploy/linux/public.sh"
echo "Path: /$WEB/   Password: sudo cat $CONF/password"
