#!/bin/bash
# One-time admin setup for kip6-pi (Raspberry Pi 4B, Raspberry Pi OS 13 Trixie).
# Run once on the Pi:  sudo bash setup_pi.sh
# It reboots the Pi at the end.
set -euo pipefail

CFG=/boot/firmware/config.txt
CMD=/boot/firmware/cmdline.txt

# Keep untouched copies so this can be undone.
[ -e "$CFG.orig" ] || cp "$CFG" "$CFG.orig"
[ -e "$CMD.orig" ] || cp "$CMD" "$CMD.orig"

# 1. Dynamixel bus on /dev/ttyAMA0 (GPIO14 TX / GPIO15 RX), same as the old Butter card:
#    the full UART goes to the GPIO pins, Bluetooth moves to the mini UART.
if ! grep -q '^dtoverlay=miniuart-bt' "$CFG"; then
  printf '\n[all]\n# Dynamixel bus on /dev/ttyAMA0 (same setup as Butter)\nenable_uart=1\ndtoverlay=miniuart-bt\n' >> "$CFG"
fi

# 2. Stop Linux using that serial port as a login console (it would send text onto the motor bus).
sed -i 's/console=serial0,[0-9]* //' "$CMD"

# 3. Camera library (works with ribbon-cable cameras) and OpenCV (also works with USB cameras).
apt-get update
apt-get install -y --no-install-recommends python3-picamera2
apt-get install -y python3-opencv python3-pip

echo
echo "Setup done. Rebooting in 5 seconds..."
sleep 5
reboot
