#!/bin/bash
# Idempotent installer for PixelPane. Run as root on the Pi from a
# copy of this repo (tools/deploy.sh does that). Safe to re-run: it only
# rebuilds, rewrites or restarts what actually changed.
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
PREFIX=/opt/pixelpane
VAR=/var/lib/pixelpane
LIB_URL=https://github.com/hzeller/rpi-rgb-led-matrix.git
LIB_COMMIT=14464b3ad8974665f75a3c82355cf872311fec21   # 2026-10-10, known good
PIOMATTER_VERSION=1.0.0                                 # Pi 5 driver, pinned like the one above
ETC=/etc/pixelpane
BOOT=/boot/firmware

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }

# Optional per-install settings (tools/deploy.sh copies deploy.env in):
#   PIXELPANE_TZ=America/Chicago   PIXELPANE_WIFI_COUNTRY=US
# shellcheck source=/dev/null
[ -f "$REPO/deploy.env" ] && . "$REPO/deploy.env"
MODEL="$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || true)"   # no device tree off a Pi: run as not-a-Pi-5
case "$MODEL" in *"Raspberry Pi 5"*) PI5=1 ;; *) PI5=0 ;; esac
echo "== $MODEL"

changed=0
reboot_needed=0

# install_file <src> <dest> <mode>: copy only if different, flag a change
install_file() {
  if ! cmp -s "$1" "$2"; then
    install -D -m "$3" "$1" "$2"
    echo "updated $2"
    changed=1
  fi
}

# write_file <dest> <mode> <<EOF ... : same, for content generated here
write_file() {
  local tmp; tmp=$(mktemp); cat > "$tmp"
  install_file "$tmp" "$1" "$2"; rm -f "$tmp"
}

# fix_vcio_group: apply the vcio udev rule now instead of at the next boot, and say
# so when /dev/vcio still isn't in the video group (the status page's power flags fail).
fix_vcio_group() {
  [ -e /dev/vcio ] || return 0
  [ "$(stat -c %G /dev/vcio)" = video ] && return 0
  udevadm trigger --name-match=vcio && udevadm settle
  [ "$(stat -c %G /dev/vcio)" = video ] \
    || echo "/dev/vcio NOT in the video group: undervoltage/throttle flags will fail"
}

# remove_graffiti_user: drop the old project's user, warning (not exiting) on failure:
# the migration branch that calls this is gone on the next run, so it would never retry.
remove_graffiti_user() {
  id graffiti >/dev/null 2>&1 || return 0
  userdel graffiti || echo "old graffiti user NOT removed: run 'userdel graffiti' by hand"
}

# trust_git_dir <dir>: let root's git use a checkout it doesn't own, adding the
# safe.directory entry only when missing (--add alone appended a copy on every run).
trust_git_dir() {
  git config --global --get-all --fixed-value safe.directory "$1" >/dev/null \
    || git config --global --add safe.directory "$1"
}

# join_group <group>: add the pixelpane user only if it isn't a member yet. usermod
# rewrites /etc/passwd under a lock even when nothing changes, so every deploy read
# as an account change in the Pi's file monitoring (2026-12-08).
join_group() {
  [[ " $(id -nG pixelpane) " == *" $1 "* ]] || usermod -a -G "$1" pixelpane
}

echo "== packages"
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  git build-essential cmake python3-dev python3-venv python3-flask python3-pil python3-numpy \
  libgraphicsmagick++-dev libwebp-dev graphicsmagick unattended-upgrades >/dev/null

# One-time move from the project's old name (Graffiti Board, 2026): keep settings,
# uploads and the already-built LED driver; drop the old service, files and user.
if [ -d /opt/graffiti ] || [ -f /etc/systemd/system/graffiti.service ]; then
  echo "== migrating from graffiti"
  systemctl disable --now -q graffiti.service 2>/dev/null || true
  rm -f /etc/systemd/system/graffiti.service /etc/udev/rules.d/99-graffiti-*.rules \
        /etc/ssh/sshd_config.d/10-graffiti.conf /etc/systemd/journald.conf.d/10-graffiti.conf \
        /etc/apt/apt.conf.d/52graffiti-upgrades
  if [ -d /var/lib/graffiti ] && [ ! -d "$VAR" ]; then mv /var/lib/graffiti "$VAR"; fi
  mkdir -p "$PREFIX"
  if [ -d /opt/graffiti/rpi-rgb-led-matrix ] && [ ! -d "$PREFIX/rpi-rgb-led-matrix" ]; then
    mv /opt/graffiti/rpi-rgb-led-matrix "$PREFIX/"
  fi
  rm -rf /opt/graffiti   # its venv has the old path baked in; a new one is built below
  remove_graffiti_user
  changed=1
fi

mkdir -p "$PREFIX"
VENV="$PREFIX/venv"
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"
if [ "$PI5" -eq 1 ]; then
  echo "== Pi 5: Adafruit PioMatter driver"
  if [ "$(cat "$VENV/.piomatter-version" 2>/dev/null)" != "$PIOMATTER_VERSION" ]; then
    "$VENV/bin/pip" install -q "Adafruit-Blinka-Raspberry-Pi5-Piomatter==$PIOMATTER_VERSION"
    echo "$PIOMATTER_VERSION" > "$VENV/.piomatter-version"
    changed=1
  fi
  write_file /etc/udev/rules.d/99-pixelpane-pio.rules 644 <<'EOF'
SUBSYSTEM=="*-pio", GROUP="gpio", MODE="0660"
EOF
else
echo "== rpi-rgb-led-matrix @ ${LIB_COMMIT:0:7}"
LIB="$PREFIX/rpi-rgb-led-matrix"
[ -d "$LIB/.git" ] || git clone -q "$LIB_URL" "$LIB"
trust_git_dir "$LIB"
if [ "$(git -C "$LIB" rev-parse HEAD)" != "$LIB_COMMIT" ] || [ ! -x "$LIB/utils/led-image-viewer" ]; then
  git -C "$LIB" fetch -q origin
  git -C "$LIB" checkout -q "$LIB_COMMIT"
  make -C "$LIB/lib" -j3 >/dev/null
  # led-image-viewer is not used by the service; it stays as a raw hardware test.
  make -C "$LIB/utils" led-image-viewer -j3 >/dev/null
  echo "built led-image-viewer"
fi
# Python bindings in the venv (it can also see Debian's Flask/Pillow/numpy).
if [ "$(cat "$VENV/.rgbmatrix-commit" 2>/dev/null)" != "$LIB_COMMIT" ]; then
  echo "building python bindings (about 4 minutes on a Pi 3)"
  (cd /tmp && "$VENV/bin/pip" install -q "$LIB")
  echo "$LIB_COMMIT" > "$VENV/.rgbmatrix-commit"
  changed=1
fi
fi

echo "== user + state dir"
id pixelpane >/dev/null 2>&1 || useradd --system --home-dir "$VAR" --shell /usr/sbin/nologin pixelpane
join_group video
getent group gpio >/dev/null && join_group gpio
install -d -o pixelpane -g pixelpane -m 755 "$VAR" "$VAR/uploads" "$VAR/cache"
chown -R pixelpane:pixelpane "$VAR"   # also fixes files carried over from an older install
# vcgencmd (undervoltage/throttle flags) needs /dev/vcio; let the video group read it.
write_file /etc/udev/rules.d/99-pixelpane-vcio.rules 644 <<'EOF'
KERNEL=="vcio", GROUP="video", MODE="0660"
EOF
fix_vcio_group

echo "== app + gifs"
# The deployed copy is the source of truth; --delete keeps the Pi in sync with it.
# Web uploads live in /var/lib/pixelpane/uploads and are never touched here.
# A deploy without a GIF library must not wipe the one already on the Pi.
if ! find "$REPO/gifs" -iname '*.gif' -print -quit | grep -q . \
   && find "$PREFIX/gifs" -iname '*.gif' -print -quit 2>/dev/null | grep -q . \
   && [ "${PIXELPANE_SYNC_EMPTY_GIFS:-0}" != 1 ]; then
  echo "no GIFs in this deploy: keeping the $(find "$PREFIX/gifs" -iname '*.gif' | wc -l) on the Pi"
  SKIP_GIFS=1
fi
sync_dir() {
  if [ -n "$(rsync -a --omit-dir-times --delete --exclude __pycache__ --itemize-changes "$1" "$2")" ]; then
    echo "synced $2"; changed=1
  fi
}
sync_dir "$REPO/pixelpane/" "$PREFIX/pixelpane/"
[ "${SKIP_GIFS:-0}" = 1 ] || sync_dir "$REPO/gifs/" "$PREFIX/gifs/"

echo "== your plugins"
# Root-owned and read-only to the service: it can write /var/lib/pixelpane, so plugins
# (which it runs as code) must not live there. Plugins from an older install move here.
install -d -o root -g root -m 755 "$ETC" "$ETC/plugins"
if [ -d "$VAR/plugins" ]; then
  for f in "$VAR"/plugins/*.py; do
    [ -e "$f" ] || continue
    [ -e "$ETC/plugins/$(basename "$f")" ] || { install -o root -g root -m 644 "$f" "$ETC/plugins/"; echo "moved plugin $(basename "$f") to $ETC/plugins"; }
  done
  rm -rf "$VAR/plugins"; changed=1
fi
# The deploy's plugins/ folder (from your library) is the source of truth when it has any.
if find "$REPO/plugins" -name '*.py' -print -quit 2>/dev/null | grep -q .; then
  if [ -n "$(rsync -a --delete --chown=root:root --chmod=D755,F644 --include '*.py' --exclude '*' --itemize-changes "$REPO/plugins/" "$ETC/plugins/")" ]; then
    echo "synced $ETC/plugins"; changed=1
  fi
fi
[ -f "$REPO/VERSION" ] && install_file "$REPO/VERSION" "$PREFIX/VERSION" 644
rm -f "$PREFIX/start-pixelpane.sh"   # the old led-image-viewer launcher

echo "== service + system config"
install_file "$REPO/system/pixelpane.service" /etc/systemd/system/pixelpane.service 644
install_file "$REPO/system/pixelpane-shutdown.path" /etc/systemd/system/pixelpane-shutdown.path 644
install_file "$REPO/system/pixelpane-shutdown.service" /etc/systemd/system/pixelpane-shutdown.service 644
install_file "$REPO/system/blacklist-rgb-matrix.conf" /etc/modprobe.d/blacklist-rgb-matrix.conf 644

# Onboard audio shares the PWM hardware the hzeller driver uses; it must be off.
if [ "$PI5" -eq 0 ] && ! grep -q '^dtparam=audio=off' "$BOOT/config.txt"; then
  sed -i 's/^dtparam=audio=on/dtparam=audio=off/' "$BOOT/config.txt"
  grep -q '^dtparam=audio=off' "$BOOT/config.txt" || echo 'dtparam=audio=off' >> "$BOOT/config.txt"
  echo "config.txt: audio off"; reboot_needed=1
fi
# Reserve core 3 for the matrix refresh thread (less flicker).
if [ "$PI5" -eq 0 ] && ! grep -qw 'isolcpus=3' "$BOOT/cmdline.txt"; then
  sed -i '1 s/$/ isolcpus=3/' "$BOOT/cmdline.txt"
  echo "cmdline.txt: isolcpus=3"; reboot_needed=1
fi

# Optional hostname (PIXELPANE_HOSTNAME=pixelpane in deploy.env).
if [ -n "${PIXELPANE_HOSTNAME:-}" ] && [ "$(hostname)" != "$PIXELPANE_HOSTNAME" ]; then
  hostnamectl set-hostname "$PIXELPANE_HOSTNAME"
  sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$PIXELPANE_HOSTNAME/" /etc/hosts
  echo "hostname: $PIXELPANE_HOSTNAME"
fi

# The clock needs local time (images ship as Europe/London).
if [ -n "${PIXELPANE_TZ:-}" ] && [ "$(timedatectl show -p Timezone --value)" != "$PIXELPANE_TZ" ]; then
  timedatectl set-timezone "$PIXELPANE_TZ"
  echo "timezone: $PIXELPANE_TZ"
fi

# Wi-Fi stays rfkill-blocked until a regulatory country is set.
if [ -n "${PIXELPANE_WIFI_COUNTRY:-}" ] && [ "$(raspi-config nonint get_wifi_country 2>/dev/null)" != "$PIXELPANE_WIFI_COUNTRY" ]; then
  raspi-config nonint do_wifi_country "$PIXELPANE_WIFI_COUNTRY"
  echo "wifi country: $PIXELPANE_WIFI_COUNTRY"
fi

echo "== hardening"
# Updates nightly; reboot at 04:00 only when an update needs it. The stock config
# only takes Debian security fixes, so Debian point releases and the Raspberry Pi
# archive (firmware, mesa, kernel) piled up until someone upgraded by hand.
write_file /etc/apt/apt.conf.d/20auto-upgrades 644 <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
write_file /etc/apt/apt.conf.d/52pixelpane-upgrades 644 <<'EOF'
Unattended-Upgrade::Origins-Pattern {
        "origin=Debian,codename=${distro_codename}-updates,label=Debian";
        "origin=Raspberry Pi Foundation,codename=${distro_codename},label=Raspberry Pi Foundation";
};
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:00";
EOF
# Keys only, once the deploying user has a key installed (the console still works).
if [ -s "/home/${SUDO_USER:-nobody}/.ssh/authorized_keys" ]; then
  write_file /etc/ssh/sshd_config.d/10-pixelpane.conf 644 <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
  sshd -t && systemctl reload ssh
fi
# Redeploys without a password: the deploying user may run exactly this installer, as
# root, from the staging folder in its own home that tools/deploy.sh fills. Anyone who
# can log in as that user can then run code as root, so ssh keys only (above) matter.
# Updates too: the homelab health check flags pending updates and they are applied
# over ssh like the other Pis', so the same user may run exactly these apt-get
# commands and reboot. Automatic security updates above stay on.
# PIXELPANE_DEPLOY_NOPASSWD=0 in deploy.env takes both rules away again.
if [ "${PIXELPANE_DEPLOY_NOPASSWD:-1}" = 0 ]; then
  if [ -e /etc/sudoers.d/pixelpane-deploy ]; then
    rm -f /etc/sudoers.d/pixelpane-deploy
    echo "sudoers: deploy rule removed"
  fi
elif [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then
  home="$(getent passwd "$SUDO_USER" | cut -d: -f6)"
  rule="$SUDO_USER ALL=(root) NOPASSWD: /usr/bin/bash $home/pixelpane-deploy/install.sh
$SUDO_USER ALL=(root) NOPASSWD: /usr/bin/apt-get update, /usr/bin/apt-get -y full-upgrade, /usr/sbin/reboot"
  if [ "$(cat /etc/sudoers.d/pixelpane-deploy 2>/dev/null)" != "$rule" ]; then
    printf '%s\n' "$rule" > /etc/sudoers.d/.pixelpane-deploy   # sudo skips names with a dot
    chmod 440 /etc/sudoers.d/.pixelpane-deploy
    if visudo -cqf /etc/sudoers.d/.pixelpane-deploy; then
      mv /etc/sudoers.d/.pixelpane-deploy /etc/sudoers.d/pixelpane-deploy
      echo "sudoers: $SUDO_USER can redeploy and run apt updates without a password"
    else
      rm -f /etc/sudoers.d/.pixelpane-deploy
      echo "sudoers: deploy rule did not validate, skipped"
    fi
  fi
fi
# Nothing here uses Bluetooth, cloud-init (first boot only) or udisks.
if ! grep -q '^dtoverlay=disable-bt' "$BOOT/config.txt"; then
  echo 'dtoverlay=disable-bt' >> "$BOOT/config.txt"
  echo "config.txt: bluetooth off"; reboot_needed=1
fi
for unit in bluetooth.service hciuart.service udisks2.service; do
  if systemctl list-unit-files "$unit" >/dev/null 2>&1 && [ "$(systemctl is-enabled "$unit" 2>/dev/null)" != masked ]; then
    systemctl disable --now -q "$unit" 2>/dev/null || true
    systemctl mask -q "$unit"
    echo "masked $unit"
  fi
done
[ -e /etc/cloud/cloud-init.disabled ] || { touch /etc/cloud/cloud-init.disabled; echo "cloud-init disabled"; }
# Trixie ships this world-readable and netplan warns "too open" on every boot. A
# statoverride, not a chmod: dpkg would put the mode back on the next upgrade.
netplan_cfg=/lib/netplan/00-network-manager-all.yaml
if [ -f "$netplan_cfg" ] && ! dpkg-statoverride --list "$netplan_cfg" >/dev/null; then
  dpkg-statoverride --update --add root root 0600 "$netplan_cfg"
  echo "netplan config: root only"
fi
# Logs in RAM: fewer SD writes. They do not survive a reboot.
write_file /etc/systemd/journald.conf.d/10-pixelpane.conf 644 <<'EOF'
[Journal]
Storage=volatile
RuntimeMaxUse=30M
EOF

systemctl daemon-reload
systemctl restart systemd-journald
systemctl enable -q pixelpane.service
systemctl enable -q --now pixelpane-shutdown.path   # POST /api/system/shutdown
if [ "$changed" -eq 1 ] || ! systemctl is-active -q pixelpane.service; then
  systemctl restart pixelpane.service
  echo "pixelpane.service restarted"
fi

sleep 3
systemctl is-active pixelpane.service
[ "$reboot_needed" -eq 1 ] && echo "REBOOT NEEDED for boot config changes"
echo "done"
