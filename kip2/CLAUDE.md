# kip2

Raspberry Pi 4 Model B with a camera, `kip2.local`, seen at 192.168.56.208 (DHCP, MAC e4:5f:01:21:3d:57), Raspberry Pi OS 13 Trixie. Same Butter HAT + two MX-28s as kip1. This folder mirrors the robot's `~/robot/` (plus `shared/*.py` next to `kip_brain.py`, without `tests/` and `setup/`). Project-wide rules (safety, reaching the robots) are in the root CLAUDE.md.

- Login: user `kip6`, same key as kip1 (`$KEY`). In the `sudo` group; sudo needs the user's password.
- This folder started as a byte-for-byte copy of the robot (2026-12-20, checksums verified) and was then **refactored to match kip1's structure** (2026-12-23), and that version runs on the robot since 2026-12-27. Not in the repo: `.venv/`, caches, `kip.log`, and camera photos (`snapshots/`, `*.jpg`, which may show people: never commit those).
- `setup/kip.service` is installed at `~/.config/systemd/user/kip.service` on the robot; `setup/setup.sh` (on the robot: `~/setup_pi.sh`) is the one-time sudo setup: `miniuart-bt` + `enable_uart`, serial console off, picamera2 + OpenCV.

## Running

```bash
# on the robot; stop the service first, only one program may use the motor bus
systemctl --user stop kip
~/robot/.venv/bin/python -u ~/robot/kip_brain.py 60      # 60 s of the full behaviour
systemctl --user start kip
tail -f ~/robot/kip.log
```

## First deploy of the refactor (all at once, the user present)

**Done 2026-12-27.** The backup `~/robot-before-refactor` stays on the robot. Kept for reference:

The new `dxl_bus.py` and `dance.py` replace old files with the same names, so a partial copy breaks the service.
1. Compare the robot's `md5sum`s with commit `f7cfd13` (the untouched copy). If a file differs, bring that change into the repo first, above all `gestures/hello.json` and `pointing_calibration.json` (both now in `kip2/data/`).
2. Stop the service, then save a copy: `cp -a ~/robot ~/robot-before-refactor`.
3. Copy together: `shared/dxl_bus.py`, `shared/kip_link.py`, `shared/motors.py`, `shared/schedule.py`, `shared/spring.py`, `shared/stamped.py`, and from `kip2/`: `kip_brain.py`, `dance.py`, `vision/`, `tools/`, `data/`. The code now reads its model, calibration and gestures from `~/robot/data/`; leave the old copies in place for going back.
4. `cd ~/robot && .venv/bin/python dxl_bus.py` (read-only): both motors answer, and the limits are the ones below.
5. With the user watching: `kip_brain.py 60`. Then start the service.

`kip.service` is unchanged. The old `camera.py`, `person_detector.py`, `follow_person.py` etc. left at the top of `~/robot/` are not used any more. They and the bring-up scripts can be deleted once the new code has proved itself; those that use the motors no longer work (they need the old driver). To go back: stop the service, copy the saved `.py` files back, start it.

## Architecture

- `kip_brain.py`: run by the service. PERCEPTION (camera → detector → person's position as a turn-motor goal), STATE MACHINE (DANCING → person seen steadily 0.5 s → TURNING → HELLO, the recorded `data/gestures/hello.json` → DANCING; greeting re-arms after 2 s of empty view (was 5 s until 2026-12-27)), SPRINGS + 50 Hz loop (every state change is a glide). Sleeps 21:00–07:00 (bows into a rest pose, torque off, camera off).
  - `Brain` is the state machine. It dances around `MIDDLE`, 60° to the left of home (towards kip1), and faces the front only to greet (the user, 2026-12-31). `TURN_TIMEOUT` is 3 s, because the turn to a visitor can be over 130°; `Kip` runs the day around it (`wake_up`, `fall_asleep`, `wait_until_cool`, `shut_down`). `Kip.awake` means torque is on; goals are only sent while it's true.
  - Temperature: the rule both robots share (`Motors.health()` in `shared/motors.py`): rest at 60 °C or on an overheating/overload alarm, until under 50 °C with no alarm. Checked every ~46 s in a gap between dance moves (a read can stall the loop), after 10 s of waiting at any moment of dancing, and after 75 s whatever it's doing. A failed check is logged and retried; 3 in a row end the program.
  - However it ends, both motors are relaxed: SIGTERM → settle upright → torque off (no settling if already relaxed), ~6 s at worst, and a second signal waits. If a motor stops answering or won't switch on, it relaxes both and exits with an error; systemd starts it again after 10 s, with all the start-up checks. So repeated restarts in `kip.log` mean a motor or cable problem. A camera failure doesn't stop it: the camera process dies with a traceback in the log, and KIP keeps dancing without noticing anyone.
- Motors: `dxl_bus.py` + `motors.py` from `shared/` (no Dynamixel SDK). Reads can stall for tens of ms, so the 50 Hz loop only sends. The motors' own acceleration ramp is off while running (`spring.py` shapes the motion) and restored at torque-off.
- `vision/`: `perception.py`: `Perception` (camera + detector in a separate process, so detections don't hold up the 50 Hz loop; looking for people is what heats the Pi: non-stop on 4 cores it reached 86 °C and throttled, 5 looks a second on 2 cores still gave 70 °C. 2 looks a second with nobody in view measured ~60 °C after 10 min on 2026-12-27, but with visitors, at 5 looks, it was 73.5 °C on 2026-12-31. So since then (the user's choice) always 2 looks a second; not measured yet. Two looks in a row that see a person start a greeting, and one missed look in between is forgiven: `DROPOUT` and `LOOK_JITTER` in `kip_brain.py` go with this rate) and `load_model` (camera pixel → turn position). `camera.py`: newest webcam frame, decoded only when asked for. `person_detector.py`: EfficientDet-Lite0 (in `data/models/`) run by LiteRT; MediaPipe can't run on a Pi 4.
- `spring.py` (now in `shared/`): `Spring`, the glide toward a target. `dance.py`: the solo dance as offsets over time, and `MAX_SWING`.
- `tests/test_brain.py`: laptop test (`python3 kip2/tests/test_brain.py`): the real behaviour code with pretend motors, camera and clock. It can't cover the real camera, the detector or real motion.
- `data/`: `pointing_calibration.json` (a line fit, RMS ~1.9°), made by `tools/calibrate_pointing.py`; `gestures/hello.json`, made by `tools/record_gesture.py`; the detector's model.
- `tools/`: run by hand from `~/robot` as `.venv/bin/python -m tools.<name>` (they import the code next to `kip_brain.py`). `live_view.py`: the camera with the detector's boxes, in a browser (stop the service first: one program per camera).
- Deleted from the repo, recoverable with `git show f7cfd13:kip2/<file>`: bring-up diagnostics (`bus_probe*.py`, `scan_*.py`, `read_motors.py`, `test_move.py`, `identify_joints.py`), the limit tools (`find_limits.py`, `set_limits.py`), the old dances (`dance.py`, not today's file of that name, and `gentle_dance.py`), and tuning (`detect_test.py`, `lag_analysis.py`, `tick_timing.py`, `logs/`). Copies are still in `~/robot/` on the robot.

## Hardware facts (different from kip1)

- Turn ID 1 is **not** multi-turn. Never run kip1's `dance.py` here.
- **Hand-measured 2026-12-27, motors off** (replaces the 2026-11-29 numbers). Yaw: left = higher ticks. Pitch: **forward = lower ticks, the opposite of kip1**. Same mechanism as kip1, see the path in `kip1/CLAUDE.md`.

  | Pitch position | Ticks | Motor 2 angle |
  |---|---|---|
  | forward hard stop | 905 | +26.2° |
  | upright | 1203 | 0° |
  | rearmost (by eye) | 1444 | -21.2° |
  | low (hard stop) | 2598 | -122.6° |

  | Yaw position | Ticks | Yaw |
  |---|---|---|
  | left, cable tight | 4067 | +175.0° |
  | home | 2076 | 0° |
  | right, cable tight | 576 | -131.8° |

  Yaw has no hard stop: the cable is the limit, measured after the user re-routed the cables. The numbers wrap from 4095 to 0 at +177.5°, so past that the code would misread where KIP faces.
- Soft limits stored in the motors on 2026-11-29 (read by the code at startup, not re-read since): yaw 1037–3668 (-91° to +140°), pitch 959–2406 (+21° to -106°). All inside the new measurements.
- What the code and `hello.json` call "upright" (2282) is really pitch **-95°**, folded down near low. kip2 dances a little above it (2186, -86°: `Brain` keeps room for its swings), and its hello rises from -95° through upright into a forward bow (920, +25°, cut to +21° by the soft limit).
- `~/robot/kip.log` grows without rotation (~9 MB on 2026-12-20, ~6,700 greetings since 2026-11-29).
