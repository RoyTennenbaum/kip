#!/bin/bash
# KIP base setup for a fresh Raspberry Pi OS (Trixie) on a Pi 3 A+.
# Run on the robot as the normal user:  bash ~/setup.sh   (sudo asks for the password once)
set -euo pipefail

echo "== 1/4 Updating the OS (can take 10-20 min on a Pi 3 A+)"
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get full-upgrade -y

echo "== 2/4 Installing tools"
sudo apt-get install -y git python3-venv python3-pip python3-dev i2c-tools python3-serial

echo "== 3/4 Turning on I2C, SPI and the GPIO serial port (as on the old KIP card)"
sudo raspi-config nonint do_i2c 0          # 0 = enable
sudo raspi-config nonint do_spi 0
sudo raspi-config nonint do_serial_cons 1  # no login console on the serial pins
sudo raspi-config nonint do_serial_hw 0    # serial port hardware on (enable_uart=1)
CFG=/boot/firmware/config.txt
if ! grep -q '^dtoverlay=miniuart-bt' "$CFG"; then
  # Old card used miniuart-bt: gives the full UART (ttyAMA0) to GPIO 14/15 for servos.
  echo 'dtoverlay=miniuart-bt' | sudo tee -a "$CFG" >/dev/null
fi

echo "== 4/4 Python environment"
mkdir -p ~/kip
[ -d ~/kip/.venv ] || python3 -m venv --system-site-packages ~/kip/.venv

echo
echo "SETUP-DONE. Rebooting in 5 seconds to apply hardware settings..."
sleep 5
sudo reboot
