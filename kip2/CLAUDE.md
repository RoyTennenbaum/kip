# kip2

Raspberry Pi 4 Model B with a camera, `kip2.local`, seen at 192.168.56.208 (DHCP, MAC e4:5f:01:21:3d:57), Raspberry Pi OS 13 Trixie. Same Butter HAT + two MX-28s as kip1. This folder mirrors the robot's `~/robot/` (plus `shared/` once deployed). Project-wide rules (safety, reaching the robots) are in the root CLAUDE.md.

- Login: user `kip6`, same key as kip1 (`$KEY`). In the `sudo` group; sudo needs the user's password.
- This folder started as a byte-for-byte copy of the robot (2026-12-20, checksums verified) and is now being **refactored to match kip1's structure**, so the repo is ahead of the robot until the next deploy. Before that deploy, compare the robot's `md5sum`s with commit `f7cfd13` (the untouched copy), to catch changes made on the robot, and save a copy of `~/robot`. Not in the repo: `.venv/`, caches, `kip.log`, and camera photos (`snapshots/`, `*.jpg`, which may show people: never commit those).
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
- `dxl_bus.py`: `ButterPortHandler`, an SDK `PortHandler` with the same GPIO18 direction switch + timed busy-wait as kip1's driver (via `lgpio`).
- `follow_person.py`: `Perception` (camera + detector in a separate process, so detections don't hold up the 50 Hz loop), `Spring`, `load_model` (camera pixel → turn position). `camera.py`: newest webcam frame. `person_detector.py`: EfficientDet-Lite0 (in `models/`) run by LiteRT; MediaPipe can't run on a Pi 4. `dance_moves.py`: the dance offsets and `MAX_SWING`.
- Calibration data: `pointing_calibration.json` (a line fit, RMS ~1.9°), made by `calibrate_pointing.py`; `gestures/hello.json`, made by `record_gesture.py`.
- `live_view.py`: the camera with the detector's boxes, in a browser (stop the service first: one program per camera).
- Deleted from the repo, recoverable with `git show f7cfd13:kip2/<file>`: bring-up diagnostics (`bus_probe*.py`, `scan_*.py`, `read_motors.py`, `test_move.py`, `identify_joints.py`), the limit tools (`find_limits.py`, `set_limits.py`), the old dances (`dance.py`, `gentle_dance.py`), and tuning (`detect_test.py`, `lag_analysis.py`, `tick_timing.py`, `logs/`). Copies are still in `~/robot/` on the robot.

## Hardware facts (different from kip1)

- Turn ID 1 is **not** multi-turn. Never run kip1's `dance.py` here.
- Joint limits: hand-measured 2026-11-29 as turn 980–3725, body 902–2463. `set_limits.py` then stored tighter ones in the motors, ~5° in from each end: **turn 1037–3668, body 959–2406**. The code reads the stored limits at startup. (Values from the script; not re-read from the motors since.)
- `~/robot/kip.log` grows without rotation (~9 MB on 2026-12-20, ~6,700 greetings since 2026-11-29).
