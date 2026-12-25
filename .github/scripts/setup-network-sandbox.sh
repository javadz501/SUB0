#!/usr/bin/env bash
set -Eeuo pipefail

SANDBOX_GROUP="sub0-sandbox"
SANDBOX_USER="sub0-sandbox"
SANDBOX_HOME="/tmp/sub0-sandbox-home"

if [[ -z "${GITHUB_ENV:-}" ]]; then
  echo "GITHUB_ENV is required." >&2
  exit 1
fi

for command_name in setpriv iptables ip6tables; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "Required sandbox command is missing: $command_name" >&2
    exit 1
  fi
done

if getent group "$SANDBOX_GROUP" >/dev/null 2>&1 || id "$SANDBOX_USER" >/dev/null 2>&1; then
  echo "Sandbox identity already exists; refusing ambiguous setup." >&2
  exit 1
fi

sudo groupadd --system "$SANDBOX_GROUP"
sudo useradd --system --no-create-home --shell /usr/sbin/nologin --gid "$SANDBOX_GROUP" "$SANDBOX_USER"
SANDBOX_UID="$(id -u "$SANDBOX_USER")"
SANDBOX_GID="$(getent group "$SANDBOX_GROUP" | cut -d: -f3)"
sudo install -d -m 0700 -o "$SANDBOX_UID" -g "$SANDBOX_GID" "$SANDBOX_HOME"

sudo iptables -w -N SUB0_SANDBOX
sudo ip6tables -w -N SUB0_SANDBOX

while read -r nameserver; do
  [[ -n "$nameserver" ]] || continue
  if [[ "$nameserver" == *:* ]]; then
    sudo ip6tables -w -A SUB0_SANDBOX -d "$nameserver" -p udp --dport 53 -j RETURN
    sudo ip6tables -w -A SUB0_SANDBOX -d "$nameserver" -p tcp --dport 53 -j RETURN
  else
    sudo iptables -w -A SUB0_SANDBOX -d "$nameserver" -p udp --dport 53 -j RETURN
    sudo iptables -w -A SUB0_SANDBOX -d "$nameserver" -p tcp --dport 53 -j RETURN
  fi
done < <(awk '$1 == "nameserver" { print $2 }' /etc/resolv.conf)

sudo iptables -w -A SUB0_SANDBOX -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
sudo ip6tables -w -A SUB0_SANDBOX -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN

for network in \
  0.0.0.0/8 \
  10.0.0.0/8 \
  100.64.0.0/10 \
  127.0.0.0/8 \
  169.254.0.0/16 \
  172.16.0.0/12 \
  192.0.0.0/24 \
  192.0.2.0/24 \
  192.88.99.0/24 \
  192.168.0.0/16 \
  198.18.0.0/15 \
  198.51.100.0/24 \
  203.0.113.0/24 \
  224.0.0.0/4 \
  240.0.0.0/4; do
  sudo iptables -w -A SUB0_SANDBOX -d "$network" -j REJECT
done

for network in \
  ::/128 \
  ::1/128 \
  ::ffff:0:0/96 \
  64:ff9b::/96 \
  100::/64 \
  2001::/23 \
  2001:db8::/32 \
  2002::/16 \
  fc00::/7 \
  fe80::/10 \
  ff00::/8; do
  sudo ip6tables -w -A SUB0_SANDBOX -d "$network" -j REJECT
done

sudo iptables -w -A SUB0_SANDBOX -j RETURN
sudo ip6tables -w -A SUB0_SANDBOX -j RETURN
sudo iptables -w -I OUTPUT 1 -m owner --uid-owner "$SANDBOX_UID" -j SUB0_SANDBOX
sudo ip6tables -w -I OUTPUT 1 -m owner --uid-owner "$SANDBOX_UID" -j SUB0_SANDBOX

printf 'SUB0_SANDBOX_UID=%s\n' "$SANDBOX_UID" >> "$GITHUB_ENV"
printf 'SUB0_SANDBOX_GID=%s\n' "$SANDBOX_GID" >> "$GITHUB_ENV"
printf 'SUB0_SANDBOX_HOME=%s\n' "$SANDBOX_HOME" >> "$GITHUB_ENV"

echo "Restricted process sandbox configured for UID ${SANDBOX_UID}."
echo "Public egress is allowed; private, loopback, link-local and reserved destinations are blocked except DNS to configured resolvers."
