#!/bin/bash
# Give this robot a new hostname, once. Run on the robot:  sudo bash set_hostname.sh kip1
# Changes only the network name (and kip1.local). The login user, its files and the kip service stay as they are.
# Safe to run twice. Undo: sudo bash set_hostname.sh <old name>
set -euo pipefail

NEW=${1:?usage: sudo bash set_hostname.sh NEWNAME}
[[ $NEW =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?$ ]] || { echo "not a valid hostname: $NEW"; exit 1; }
[ "$(id -u)" = 0 ] || { echo "run it with sudo"; exit 1; }
OLD=$(hostname)
UD=/boot/firmware/user-data

# 1. Raspberry Pi Imager set the name through cloud-init, which re-applies it from the boot partition at
#    every boot. Change it there too (keeping a copy), or the old name comes back after a reboot.
if [ -f "$UD" ]; then
  [ -e "$UD.before-rename" ] || cp "$UD" "$UD.before-rename"
  sed -i -E "s/^(hostname:[[:space:]]*).*/\1\"$NEW\"/; s/^(fqdn:[[:space:]]*).*/\1\"$NEW\"/" "$UD"
fi
# ...and tell cloud-init to leave the hostname alone from now on.
if [ -d /etc/cloud ]; then
  mkdir -p /etc/cloud/cloud.cfg.d
  printf 'preserve_hostname: true\n' > /etc/cloud/cloud.cfg.d/99-keep-hostname.cfg
fi

# ...but at boot cloud-init restores its CACHED copy of that setup (still the old name) and rewrites
# /etc/hosts from a template every boot. So write the name into the template itself (its own option a.).
TMPL=/etc/cloud/templates/hosts.debian.tmpl
if [ -f "$TMPL" ]; then
  [ -e "$TMPL.before-rename" ] || cp "$TMPL" "$TMPL.before-rename"
  sed -i -E "s/^127\.0\.1\.1[[:space:]].*/127.0.1.1 $NEW/" "$TMPL"
fi

# 2. The name for local lookups first (so sudo can still resolve this machine), then the hostname itself.
if grep -q '^127\.0\.1\.1' /etc/hosts; then
  sed -i -E "s/^127\.0\.1\.1.*/127.0.1.1\t$NEW/" /etc/hosts
else
  printf '127.0.1.1\t%s\n' "$NEW" >> /etc/hosts
fi
hostnamectl set-hostname "$NEW"

# 3. Announce the new name on the network as NEW.local.
systemctl restart avahi-daemon 2>/dev/null || true

# 4. Prove what the next boot will write: run cloud-init's /etc/hosts step once, now (it only writes /etc/hosts).
if [ -f "$TMPL" ] && command -v cloud-init >/dev/null; then
  cloud-init single --name update_etc_hosts --frequency always >/dev/null 2>&1 \
    && echo "boot check: cloud-init rewrote /etc/hosts as it will at the next boot" \
    || echo "boot check: could not run cloud-init's hosts step (the rename itself is done)"
fi

echo "renamed: $OLD -> $(hostname)"
grep '^127\.0\.1\.1' /etc/hosts
[ -f "$UD" ] && grep -E '^(hostname|fqdn):' "$UD" || true
