# kip6

Raspberry Pi 4 Model B with a camera, hostname `kip6-pi` (`kip6-pi.local`), user `kip6`, on the lab Wi-Fi.
It runs `kip_brain.py`: it dances, and when its camera sees a person for half a second, it turns to them and
plays a recorded hello bow. It sleeps from 21:00 to 07:00 and rests if its motors get warm.

This folder is a backup of the robot's `~/robot/` (copied 2026-12-20), without its Python environment, log and
camera photos. Commands below are for **PowerShell on a Windows laptop** on the lab Wi-Fi, with the same SSH key
as KIP white (see [white/README.md](../white/README.md) for making one).

## Log in
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 kip6@kip6-pi.local
```

## The `kip` service
On the robot, after logging in:
```bash
export XDG_RUNTIME_DIR=/run/user/$(id -u)
systemctl --user stop kip       # stop (settles upright, relaxes the motors)
systemctl --user start kip
systemctl --user status kip
tail -f ~/robot/kip.log         # live log: state changes, greetings, temperatures
grep -c greeting ~/robot/kip.log  # greetings so far
```

## Set up from scratch (outline)
1. Flash Raspberry Pi OS (64-bit) with hostname `kip6-pi`, user `kip6`, the lab Wi-Fi and SSH on.
2. Copy this folder to `~/robot/` and `setup_pi.sh` to `~`, then run `sudo bash setup_pi.sh` (frees the GPIO serial
   port for the motors, installs the camera library and OpenCV, reboots).
3. Make the Python environment: `python3 -m venv --system-site-packages ~/robot/.venv`, then install
   `dynamixel-sdk`, `mediapipe` and `pyserial` into it with `~/robot/.venv/bin/pip install …`.
4. Install `kip.service` to `~/.config/systemd/user/`, run `systemctl --user enable --now kip`, and
   `sudo loginctl enable-linger kip6` so it starts at power-up.

Step 3's package list was read from the robot's environment, not from a tested fresh install.
