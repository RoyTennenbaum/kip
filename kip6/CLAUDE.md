# kip6

Raspberry Pi 4 Model B with a camera, `kip6-pi.local`, seen at 192.168.56.208 (DHCP, MAC e4:5f:01:21:3d:57), Raspberry Pi OS 13 Trixie. Same Butter HAT + two MX-28s as KIP white. This folder mirrors the robot's `~/robot/` (plus `shared/` once deployed). Project-wide rules (safety, reaching the robots) are in the root CLAUDE.md.

- Login: user `kip6`, same key as white (`$KEY`). In the `sudo` group; sudo needs the user's password.
- This folder is a **backup** copied 2026-12-20 (checksums verified), without `.venv/`, caches, `kip.log` and camera photos (`snapshots/`, `*.jpg`, which may show people: never commit those). Before editing, check the robot hasn't changed since (compare `md5sum`), and re-copy if it has. The code reads like another learner's lesson project ("lessons 14–16", "the learner's choice"): keep its style.
- `kip.service` is installed at `~/.config/systemd/user/kip.service` on the robot; `setup_pi.sh` was in `~` (one-time sudo setup: `miniuart-bt` + `enable_uart`, serial console off, picamera2 + OpenCV).

## Running

```bash
# on the robot; stop the service first, only one program may use the motor bus
systemctl --user stop kip
~/robot/.venv/bin/python -u ~/robot/kip_brain.py 60      # 60 s of the full behaviour
systemctl --user start kip
tail -f ~/robot/kip.log
```

## Architecture

- `kip_brain.py`: run by the service. PERCEPTION (camera → detector → person's position as a turn-motor goal), STATE MACHINE (DANCING → person seen steadily 0.5 s → TURNING → HELLO, the recorded `gestures/hello.json` → DANCING; greeting re-arms after 5 s of empty view), SPRINGS + 50 Hz loop (every state change is a glide). Sleeps 21:00–07:00 (bows into a rest pose, torque off, camera off). Rests at 65 °C, resumes at 55 °C. SIGTERM → settle upright → torque off.
- `kip_motors.py`: `Motors` = both motors via the **Dynamixel SDK** (`.venv`): careful reads/verified writes for setup, send-only SYNC_WRITE for 50 Hz streaming (reads can stall ~50 ms, so loops never read). Sets Goal Acceleration to 0 while running (smoothing is done in software) and restores it on torque-off.
- `dxl_bus.py`: `ButterPortHandler`, an SDK `PortHandler` with the same GPIO18 direction switch + timed busy-wait as white's driver (via `lgpio`).
- `follow_person.py`: `Perception` (camera thread), `Spring`, `load_model` (MediaPipe EfficientDet-Lite0 in `models/`). `dance_moves.py`: the dance offsets and `MAX_SWING`.
- Calibration data: `limits_measured.json`, `joint_roles.json`, `pointing_calibration.json` (camera pixel → turn position, a line fit, RMS ~1.9°).
- Everything else (`bus_probe*.py`, `scan_*.py`, `find_limits.py`, `set_limits.py`, `test_move.py`, `lag_analysis.py`, `logs/*.csv`, …) is bring-up and tuning history.

## Hardware facts (different from white)

- Turn ID 1 is **not** multi-turn: limits 980–3725, stored in the motor. Body ID 2: 902–2463. Never run white's `dance.py` here.
- `~/robot/kip.log` grows without rotation (~9 MB on 2026-12-20, ~6,700 greetings since 2026-11-29).
