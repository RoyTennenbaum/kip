# kip2

Raspberry Pi 4 Model B with a camera, hostname `kip2` (`kip2.local`), user `kip6`, on the lab Wi-Fi.
It runs `kip_brain.py`: it dances, and when its camera sees a person for half a second, it turns to them and
plays a recorded hello bow. It sleeps from 21:00 to 07:00 and rests if its motors get warm.

This folder is the code for the robot's `~/robot/`, without its Python environment, log and camera photos.
Commands below are for **PowerShell on a Windows laptop** on the lab Wi-Fi, with the same SSH key as kip1 (see [kip1/README.md](../kip1/README.md) for making one).

## Log in
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 kip6@kip2.local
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

## Tools you run by hand
Stop the service first, then on the robot, from `~/robot`:
```bash
.venv/bin/python -m tools.live_view             # the camera with the detector's boxes, in a browser
.venv/bin/python -m tools.record_gesture hello  # teach a new hello by moving KIP by hand (KIP moves!)
.venv/bin/python -m tools.calibrate_pointing    # which way to turn for a person at each spot (KIP moves!)
```

## Set up from scratch (outline)
1. Flash Raspberry Pi OS (64-bit) with hostname `kip2`, user `kip6`, the lab Wi-Fi and SSH on.
2. Copy `kip_brain.py`, `dance.py`, `spring.py`, `vision/`, `tools/` and `data/` to `~/robot/`, with `dxl_bus.py`, `kip_link.py`,
   `motors.py`, `schedule.py` and `stamped.py` from `../shared/` next to `kip_brain.py`. Copy `setup/setup.sh` to `~`, then run `sudo bash setup.sh` (frees the GPIO serial
   port for the motors, installs the camera library and OpenCV, reboots).
3. Make the Python environment: `python3 -m venv --system-site-packages ~/robot/.venv`, then install
   `ai-edge-litert` and `pyserial` into it with `~/robot/.venv/bin/pip install …`.
4. Install `setup/kip.service` to `~/.config/systemd/user/`, run `systemctl --user enable --now kip`, and
   `sudo loginctl enable-linger kip6` so it starts at power-up.

Step 3's package list comes from what the code imports, not from a tested fresh install.
