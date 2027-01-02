#!/bin/bash
# Puts the portal on the internet at https://PUBLIC_IP, behind a long password. Run setup.sh first. Safe to run again.
#
#   bash ~/batman/app/deploy/linux/public.sh              turn on (keeps the password it made before)
#   bash ~/batman/app/deploy/linux/public.sh --new-password
#   bash ~/batman/app/deploy/linux/public.sh --off
#
# Caddy answers on ports 80 and 443, asks for the password before anything reaches the portal, and gets and renews
# a Let's Encrypt certificate for the IP address. The portal itself stays on 127.0.0.1. The login is in
# ~/batman/portal-login.txt. Other pages on this server (storage/) have their own file in /etc/caddy/extra: they get
# their own path and do not use this login. Ports 80 and 443 must be open in the AWS security group.
set -euo pipefail
BASE="$HOME/batman"; LOGIN="$BASE/portal-login.txt"; CONF=/etc/caddy/Caddyfile
export DEBIAN_FRONTEND=noninteractive

if [ "${1:-}" = --off ]; then
    sudo systemctl disable --now caddy
    echo "The public address is off."
    exit 0
fi

curl -fs http://127.0.0.1:8050/healthz >/dev/null || { echo "The portal is not running. Run setup.sh first."; exit 1; }
if curl -fs http://127.0.0.1:8050/api/auth/state | grep -Eq '"has_passcode": *false'; then
    echo "Set the portal's passcode first, or the first visitor could choose it."; exit 1
fi

# PUBLIC_IP, PUBLIC_TLS=internal (a self-signed certificate) and PUBLIC_PORT are for tests
IP="${PUBLIC_IP:-}"; PORT="${PUBLIC_PORT:-443}"
if [ -z "$IP" ]; then
    token=$(curl -fsS -m 5 -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token)
    IP=$(curl -fsS -m 5 -H "X-aws-ec2-metadata-token: $token" http://169.254.169.254/latest/meta-data/public-ipv4)
fi
[[ "$IP" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || { echo "No public IPv4 address found."; exit 1; }
if [ "${PUBLIC_TLS:-}" = internal ]; then
    TLS="tls internal"
else
    TLS="tls {
		issuer acme {
			profile shortlived
		}
	}"                                  # the only kind of certificate Let's Encrypt gives for an IP address
fi

if ! command -v caddy >/dev/null; then
    sudo install -dm755 /etc/apt/keyrings
    curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key | sudo gpg --batch --yes --dearmor -o /etc/apt/keyrings/caddy.gpg
    echo "deb [signed-by=/etc/apt/keyrings/caddy.gpg] https://dl.cloudsmith.io/public/caddy/stable/deb/debian any-version main" |
        sudo tee /etc/apt/sources.list.d/caddy.list >/dev/null
    sudo apt-get -o DPkg::Lock::Timeout=300 update -q >/dev/null
    sudo -E apt-get -o DPkg::Lock::Timeout=300 install -yq caddy >/dev/null
    sudo systemctl stop caddy                         # its welcome page
fi

if [ "${1:-}" = --new-password ] || [ ! -s "$LOGIN" ]; then
    # 20 characters without look-alikes (about 98 bits), in groups that are easy to type on a phone
    pw=$(python3 -c "import secrets as s; print('-'.join(''.join(s.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(5)) for _ in range(4)))")
    (umask 077; printf 'User name: batman\nPassword: %s\n' "$pw" > "$LOGIN")
fi
hash=$(sed -n 's/^Password: //p' "$LOGIN" | caddy hash-password)
[[ "$hash" == '$2'* ]] || { echo "Could not make the password hash."; exit 1; }

# Browsers send no name for an IP address, and the server only knows its private one: hence default_sni.
sudo tee "$CONF.new" >/dev/null <<CADDY
{
	default_sni $IP
}
https://$IP:$PORT {
	$TLS
	import /etc/caddy/extra/*.caddy
	handle {
		basic_auth {
			batman $hash
		}
		reverse_proxy 127.0.0.1:8050 {
			header_up -Authorization
			header_down Set-Cookie "\$" "; Secure"
		}
	}
}
CADDY
sudo chown root:caddy "$CONF.new"; sudo chmod 640 "$CONF.new"
sudo caddy validate --adapter caddyfile --config "$CONF.new" >/dev/null 2>&1 || { echo "Caddy does not accept the configuration."; exit 1; }
sudo mv "$CONF.new" "$CONF"
sudo systemctl enable -q caddy
sudo systemctl restart caddy
sleep 3
systemctl is-active -q caddy || { echo "Caddy stopped again, perhaps because another program uses port 80 or $PORT: journalctl -u caddy"; exit 1; }
echo "Public address: https://$IP   Login: $LOGIN"
echo "If it does not open: ports 80 and 443 in the AWS security group, then journalctl -u caddy"
