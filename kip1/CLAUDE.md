# kip1

Raspberry Pi 3 A+, `kip1` @ 192.168.57.32, Raspberry Pi OS Lite 64-bit Trixie. This folder is deployed to `~/kip/` on the robot (plus `shared/`). Project-wide rules (safety, reaching the robots) are in the root CLAUDE.md.

## Running

```bash
# on the robot; stop the service first, only one program may use the motor bus
systemctl --user stop kip
cd ~/kip && timeout 60 python3 -u dance.py once groove   # one loop; styles: basic, groove
python3 dxl_bus.py                                        # read-only status dump of both motors
systemctl --user start kip
```

When running a dance, verify the output contains `torque on (verified)` and ends with `torque off (verified)`.

## First deploy of the refactor (all at once, the user present)

**Done 2026-12-27** (test dance ran well; the on-robot backup was deleted at the user's request, the old code is commit `f7cfd13`). The hello was tried with kip2 the same day and works. Kept for reference:

1. Compare the robot's `md5sum`s of `dance.py`, `kip_idle.py` and `dxl_bus.py` with `git show f7cfd13:kip1/<file> | md5sum`. If one differs, bring that change into the repo first.
2. Stop the service, then save a copy: `cp -a ~/kip ~/kip-before-refactor`.
3. Copy together to `~/kip/`: `kip1/dance.py`, `kip1/kip_idle.py`, `kip1/follower.py`, `shared/dxl_bus.py`, `shared/kip_link.py`, `shared/motors.py`, `shared/routines.py`, `shared/schedule.py`, `shared/stamped.py`. Check `timedatectl` on the robot: right local time and time zone, or it sleeps at the wrong hours (kip1 had no sleep hours before).
4. `cd ~/kip && python3 dxl_bus.py` (read-only): both motors answer, no `MOTOR ALARM`.
5. With the user watching: `timeout 60 python3 -u dance.py once groove`. It should look like the approved groove, but slower and softer.
6. Stop it halfway once (Ctrl-C): it must go to the rest pose and print `torque off (verified)`. Then start the service.

`kip.service` is unchanged. To go back: stop the service, `cp ~/kip-before-refactor/*.py ~/kip/`, start it. (The extra files left behind do no harm.)

## Architecture

- `dxl_bus.py` (in `shared/`): the whole driver (no Dynamixel SDK). Protocol 1.0 on `/dev/ttyAMA0` @ 57600. The bus is half-duplex through a 74HC244 buffer: **BCM GPIO18 HIGH = send, LOW = listen**, switched back LOW after a timed busy-wait of `len*10/baud + 100µs`. Do not replace this with `ser.flush()`: it returns too late and every reply is lost (looks like dead hardware). `REG` maps names to MX-28 control-table `(address, size)`. Uses system `python3-serial` and `python3-lgpio`.
- Status Return Level is 1: plain `write()` gets no reply and can be silently lost. Anything that matters goes through `write_verified()` (write, read back, retry), which `Motors` in `motors.py` (in `shared/`) uses for everything but motion.
- `dance.py`: motion library + CLI. Routines are data in `shared/routines.py`: lists of `(turn_frac, bow_frac, beats)` scaled by `STYLES[style] = (routine, turn_deg, bow_deg, beat_s)`. `run()` enforces the safety pattern: temp and alarm check → verified speed/accel/goal/torque-on (raises and relaxes both if not confirmed) → slow glide to `DANCE_POSE` (folded down, pitch -86°, where kip2 dances) → every goal clamped, both motors in one packet → `finally`: turn back home, bow to `REST_BACK`, verified torque off, protected from a second stop signal. Keep new motion inside this pattern.
- Motor alarms: overheating or overload stops the dance within ~0.3 s (normal cleanup), and `kip_idle.py` won't start a dance until it's gone; an overload may need a power cycle. `wait()` reads both motors every 0.25 s during a move. That doesn't touch the motion: the motors carry out a move by themselves, and the wait still ends on time. Voltage and angle-limit alarms are only logged.
- Hello: `kip_idle.py` gives `dance.run` a `visitor()` function, asked every 20 ms, also in the middle of a move. If true and `health()` is fine, KIP turns to the front (`together()`, also when it dances alone) and plays kip2's bow (`shared/hello_bow.py`, from folded down at -95° through upright to a +21° forward bow, i.e. towards higher numbers) as 50 goals a second through the same spring as kip2, with the bow motor's ramp off, then glides back and dances on. Hot or alarm means no bow. Hellos that arrive while it rests or sleeps are dropped. `HELLO_DEPTH` scales the bow. A gentle 25° bow measured 24.6° on the robot (2026-12-27); **the full-depth, fast bow is untested there**: try it shallow first and watch for tipping. Both robots' measured bow ranges agree (kip1 124° forward and 16° back, kip2 121° and 16°).
- `follower.py`: the rules for kip2's messages (the user's code). `tests/test_follower.py` tests it.
- `tests/test_dance.py`: laptop test (`python3 kip1/tests/test_dance.py`) of `dance.py` and `kip_idle.py` with pretend motors and clock.
- `kip_idle.py` + `setup/kip.service`: systemd user service (installed at `~/.config/systemd/user/kip.service`): dances without breaks in random styles and sleeps 21:00–07:00 (`shared/schedule.py`; user's decision 2026-12-24: no rests except for heat or alarms), cool-down by the shared temperature rule, SIGTERM → clean rest. Logs to `~/kip/kip.log`. Linger enabled 2026-12-20.
- Approved version: the git tag `groove-approved` (groove tested and approved on the robot 2026-12-03); restore with `git show groove-approved:dance.py > kip1/dance.py` (in that commit the file is at the top level). The refactored `dance.py` made exactly the same moves (compared on the laptop 2026-12-23) until 2026-12-27, when the user found groove too snappy: now 35° turns (was 45°), 0.65 s beats (was 0.45), turn acceleration 25 (was 60, both styles). The user calls this a **draft dance**: it ran well on the robot, but will change. The approved file still runs by hand with today's `shared/`, but doesn't stop on motor alarms, and `kip_idle.py` can't use it (no "any" style). The robot keeps its own frozen copy in `~/kip/approved/`; don't edit it.
- `setup/setup.sh`: one-time OS setup the user runs (sudo asks once): UART freed via `miniuart-bt`, serial console off, venv.
- Deleted from the repo, recoverable: bring-up diagnostics (`probe_*.py`, `find_*.py` incl. the hand-measuring `find_limits.py`, `dxl_ping.py`) via `git show 3248757:<file>`; `old-card/` (boot files from the original Butter SD card) via `50f7e10`. Copies of the diagnostics may still be in `~/kip/` on the robot.

## Hardware facts the code depends on

- ID 1 = turn (yaw), in **multi-turn mode** (CW = CCW limit = 4095) because KIP's front sits on the 0/4095 seam; positions are signed 16-bit, mask goals with `& 0xFFFF`.
  **Hand-measured 2026-12-27, motors off** (left = higher numbers):

  | Position | Ticks | Yaw |
  |---|---|---|
  | left, cable tight | 5946 | +160.8° |
  | home | 4117 | 0° |
  | right, cable tight | -46 | -365.9° |

  No hard stop was reached: **the cable is the limit**, so these depend on how it is routed. KIP faces almost the same way at home and one full turn to the right (~21), but there the cable is wound up. `dance.py` (since 2026-12-31) knows `HOME` = 4117, or 21 when the motor's turn counter restarted, dances 60° to the right of it (towards kip2) and rests at home. Started more than 45° outside the part between home and the dance, it prints `not near home`, dances where it is and turns at most 45°. It can't see whether the cable is wound up, so KIP must start with its cable loose.
- ID 2 = bow (pitch). **Hand-measured 2026-12-27, motors off** (replaces the old "forward = lower numbers, upright 3002", which was wrong):

  | Position | Ticks | Motor 2 angle | What the body does |
  |---|---|---|---|
  | forward hard stop | 3229 | +25.8° | leans forward, face towards the floor |
  | upright | 2936 | 0° | straight up, tall |
  | **rearmost** (not a stop) | 2588 | -30.6° | the head is as far back as it goes; past this the body goes down |
  | **low** (the other hard stop) | 1541 | -122.6° | folded down as low as it goes, leaning back only slightly, face still to the front |

  Motor 2 doesn't tilt the body directly. It turns a crank bolted to the body's lower end, while the body's slot slides over a fixed pin at the top of the post (worked out from the user's photos). So one motor moves the body along **one fixed path: forward lean, upright, back lean, then down**. Its angle is not the body's lean angle, and lean and height can't be chosen separately. Yaw only rotates that path around the vertical axis.
  With torque off KIP stays where it is left, anywhere on the path. (The old note that it falls to ~1540 or ~3200 was wrong.)
- Moving Speed 0 = **full** speed (never send 0). Goal Acceleration (reg 73) 0 = unlimited and jolts rock the base: turn does the punchy moves, bow stays slow (accel 10).
- Temperature rule: the same for both robots, `Motors.health()` in `shared/motors.py`: rest at 60 °C or on an overheating/overload alarm, until under 50 °C with no alarm. Checked before every dance and after every loop.

## Problems already solved (don't re-debug these)

| Symptom | Cause | Fix |
|---|---|---|
| Couldn't log in to the old SD card | Unknown user/password | Wiped and reflashed; saved boot files to `old-card/` first (now only in git history) |
| Imager: "access denied" mid-write | Windows pop-up interrupted the write; Imager still held the disk | Close Imager, `diskpart` → `clean`, write again |
| SSH key login refused after flashing | Imager's key field got the fingerprint (`SHA256:…`), not the key | Patched `user-data` on the boot partition with the full `ssh-ed25519 AAAA…` line |
| Robot unreachable from WSL | WSL's NAT network can't see `192.168.57.0/24` | Use Windows `ssh.exe`/`scp.exe` from bash |
| `& "…ssh.exe"` → "unexpected token &" | PowerShell syntax pasted into bash | Use the `/mnt/c/...` path form in bash |
| Motors never replied (zero bytes) | Direction pin switched after `ser.flush()`, too late; pin/baud sweeps all failed the same way | GPIO18 + timed busy-wait (from the lab's bring-up notes for another KIP) |
| Dance refused to start / turn spun the long way | Turn home on the 0/4095 seam | Multi-turn mode, signed positions, goals `& 0xFFFF` |
| Torque stayed on after stopping | Unverified torque-off write was lost | `write_verified()` for torque off |
| Base rocked during groove (user's video) | Unlimited acceleration + fast bow reversals | Goal Acceleration set; turn does punchy moves, bow slow |
| Run printed success but KIP didn't move | Torque-on write lost, never checked | All setup writes verified; `run()` raises if torque-on isn't confirmed |
| KIP left folded forward (bow ~1541, below safe min) | It was at **low**. Explained then as falling when torque went off, but KIP holds its position with torque off, so the dance most likely just stopped there | The dance glides to `DANCE_POSE` first and ends there |
| `bow.py` (keyframe bows from photos) | Buggy; user deleted it | Back to `dance.py`; groove approved 2026-12-03 |
| `systemctl poweroff` over SSH fails | Needs interactive auth | User runs `ssh -t … "sudo poweroff"` themselves |
| Service only ran while someone was logged in | User service without linger | `sudo loginctl enable-linger milab-kip-white` (done 2026-12-20) |
