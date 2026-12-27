#!/bin/bash
# BATMAN server setup for Ubuntu 24.04 (64-bit x86). Safe to run again. Run as the normal user, not root:
#
#   curl -fsSL https://raw.githubusercontent.com/Abhishek-kmr525/BATMAN-NEW/claude/adoring-maxwell-j24gn4/deploy/linux/setup.sh | bash
#
# Installs Wine and MetaTrader 5 (the steps of MetaQuotes' own Linux script, unattended), a private desktop
# to show MT5 on, the portal, and a timer that follows GitHub. Everything of BATMAN is in ~/batman. Desktop and portal listen on this server only.
# It never attaches the EA to a chart and never turns Algo Trading on.
set -euo pipefail

main() {      # read completely before anything runs, because the script may arrive through a pipe

BRANCH="${BRANCH:-claude/adoring-maxwell-j24gn4}"
REPO=https://github.com/Abhishek-kmr525/BATMAN-NEW.git
MT5_URL=https://download.mql5.com/cdn/web/metaquotes.software.corp/mt5/mt5setup.exe
BASE="$HOME/batman"
export WINEPREFIX="$BASE/mt5" WINEDEBUG=-all DISPLAY=:1
MT5_DIR="$WINEPREFIX/drive_c/Program Files/MetaTrader 5"

step() { printf '\n== %s\n' "$*"; }
[ "$(id -u)" != 0 ] || { echo "Run this as your normal user, not with sudo."; exit 1; }
. /etc/os-release
[ "$ID" = ubuntu ] || { echo "This setup is for Ubuntu."; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt_install() { sudo -E apt-get -o DPkg::Lock::Timeout=300 install -yq "$@" >/dev/null; }

step "Programs"
sudo apt-get -o DPkg::Lock::Timeout=300 update -q >/dev/null
apt_install git curl python3-venv tigervnc-standalone-server tigervnc-tools openbox
if ! command -v wine >/dev/null; then
    sudo dpkg --add-architecture i386
    sudo install -dm755 /etc/apt/keyrings
    curl -fsSL https://dl.winehq.org/wine-builds/winehq.key | gpg --dearmor | sudo tee /etc/apt/keyrings/winehq-archive.key >/dev/null
    sudo curl -fsSL -o "/etc/apt/sources.list.d/winehq-$VERSION_CODENAME.sources" \
        "https://dl.winehq.org/wine-builds/ubuntu/dists/$VERSION_CODENAME/winehq-$VERSION_CODENAME.sources"
    sudo apt-get update -q >/dev/null
    apt_install --install-recommends winehq-staging        # the build MetaQuotes' script uses
fi
wine --version

step "Code in $BASE"
mkdir -p "$BASE/store"
[ -d "$BASE/app/.git" ] || git clone -q --branch "$BRANCH" "$REPO" "$BASE/app"
echo "$BRANCH" > "$BASE/branch"
rm -f "$BASE/bad-commit" "$BASE/ea-state"
[ -x "$BASE/app/portal/.venv/bin/python" ] || python3 -m venv "$BASE/app/portal/.venv"
"$BASE/app/portal/.venv/bin/pip" install -q --disable-pip-version-check -r "$BASE/app/portal/requirements.txt"
cat > "$BASE/env" <<EOF
WINEPREFIX=$WINEPREFIX
WINEDEBUG=-all
DISPLAY=:1
BATMAN_WINEPREFIX=$WINEPREFIX
BATMAN_STORE_DIR=$BASE/store
BATMAN_HOST=127.0.0.1
BATMAN_PORT=8050
EOF

step "Services"
if [ ! -f "$BASE/vnc-password.txt" ]; then           # VNC uses at most 8 characters; reachable only through SSH
    (umask 077; openssl rand -hex 4 > "$BASE/vnc-password.txt")
fi
(umask 077; tigervncpasswd -f < "$BASE/vnc-password.txt" > "$BASE/vnc-passwd")
unit() {   # unit <name> <description> <after> : the [Service] lines come from stdin
    { printf '[Unit]\nDescription=%s\nAfter=network-online.target %s\nWants=network-online.target\n\n[Service]\nUser=%s\nEnvironmentFile=%s\n' "$2" "$3" "$USER" "$BASE/env"
      cat; printf '\n[Install]\nWantedBy=multi-user.target\n'; } | sudo tee "/etc/systemd/system/$1.service" >/dev/null
}
unit batman-desktop "BATMAN desktop (VNC, this server only)" "" <<EOF
ExecStart=/usr/bin/Xtigervnc :1 -localhost=1 -rfbport 5901 -geometry 1440x860 -depth 24 -SecurityTypes VncAuth -PasswordFile $BASE/vnc-passwd -AlwaysShared
Restart=always
RestartSec=2
EOF
unit batman-wm "BATMAN window manager" batman-desktop.service <<EOF
ExecStart=/usr/bin/openbox
Restart=always
RestartSec=2
EOF
# KillMode=process: MT5 restarts itself after its own updates, and the portal starts MT5 for backtests.
# Neither may be killed together with the process that started it.
unit batman-mt5 "MetaTrader 5" "batman-desktop.service batman-wm.service" <<EOF
WorkingDirectory=$MT5_DIR
ExecStart=/usr/bin/wine terminal64.exe
KillMode=process
EOF
unit batman-portal "BATMAN portal" batman-desktop.service <<EOF
WorkingDirectory=$BASE/app/portal
ExecStart=$BASE/app/portal/.venv/bin/python server.py
KillMode=process
Restart=always
RestartSec=3
EOF
unit batman-update "BATMAN update from GitHub" batman-portal.service <<EOF
Type=oneshot
ExecStart=/bin/bash $BASE/app/deploy/linux/update.sh
EOF
printf '[Unit]\nDescription=BATMAN update every minute\n\n[Timer]\nOnBootSec=90\nOnUnitInactiveSec=60\n\n[Install]\nWantedBy=timers.target\n' |
    sudo tee /etc/systemd/system/batman-update.timer >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable -q --now batman-desktop batman-wm
sudo systemctl stop batman-update.timer 2>/dev/null || true
for _ in $(seq 30); do [ -S /tmp/.X11-unix/X1 ] && break; sleep 1; done

step "MetaTrader 5"
if [ ! -f "$MT5_DIR/terminal64.exe" ]; then
    # Without these overrides Wine stops at a window asking to install Mono and Gecko
    WINEDLLOVERRIDES="mscoree=;mshtml=" timeout 300 wineboot -u
    WINEDLLOVERRIDES="mscoree=;mshtml=" timeout 120 winecfg -v win11 || true
    curl -fsSL -o /tmp/mt5setup.exe "$MT5_URL"
    (cd /tmp && nohup wine mt5setup.exe /auto >/dev/null 2>&1 &)
    for _ in $(seq 120); do
        [ -f "$MT5_DIR/terminal64.exe" ] && [ -f "$MT5_DIR/MetaEditor64.exe" ] && break; sleep 5
    done
    [ -f "$MT5_DIR/MetaEditor64.exe" ] || { echo "MT5 did not install in 10 minutes. Look at the desktop, then run this again."; exit 1; }
    sleep 20                                          # the installer opens MT5 itself when it is done
    wine taskkill /IM terminal64.exe >/dev/null 2>&1 || true
    sleep 5
fi
sudo systemctl enable -q batman-mt5
pgrep -f terminal64.exe >/dev/null || sudo systemctl start batman-mt5

step "Portal, EA and updates"
sudo systemctl enable -q batman-portal
sudo systemctl restart batman-portal
for _ in $(seq 60); do curl -fs http://127.0.0.1:8050/healthz >/dev/null && break; sleep 2; done
curl -fs http://127.0.0.1:8050/healthz >/dev/null || { echo "The portal did not start: journalctl -u batman-portal"; exit 1; }
sudo systemctl start batman-update || true
sudo systemctl enable -q --now batman-update.timer

printf '\nBATMAN SETUP DONE\n'
echo "MT5    : $(pgrep -f terminal64.exe >/dev/null && echo running || echo NOT running)"
echo "EA     : $(find "$WINEPREFIX/drive_c" -name BatmanGold.ex5 | grep -q . && echo 'BatmanGold is ready in MT5 (not on a chart)' || echo 'not compiled yet: journalctl -u batman-update')"
echo "Portal : 127.0.0.1:8050, desktop 127.0.0.1:5901 (password in $BASE/vnc-password.txt)"
echo "GitHub : follows $BRANCH"
}

main </dev/null
