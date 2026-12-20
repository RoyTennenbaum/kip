# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Python code for KIP, a lab-owned (MiLab) robot: a Raspberry Pi 3 A+ (`milab-kip-white` @ `192.168.57.32`, Wi-Fi `milab_idc`, Raspberry Pi OS Lite 64-bit Trixie) with a Butter Robotics HAT driving two Dynamixel MX-28T servos. The code is edited on the laptop and **runs only on the robot** in `~/kip/`. Git repo (branch `main`). There is no build or lint; checks are `python3 -m py_compile <file>` locally, then running on the robot. `README.md` holds the user-facing commands (PowerShell form).

## Reaching the robot

WSL cannot reach the lab network. Always use the Windows OpenSSH binaries from bash. `KEY` is the Windows path of the SSH key installed on the robots (`C:\Users\<name>\.ssh\kip_ed25519`); the real path for this laptop is in `CLAUDE.local.md`, if present.

```bash
KEY='C:\Users\<name>\.ssh\kip_ed25519'
SSH="/mnt/c/Windows/System32/OpenSSH/ssh.exe -i $KEY -o BatchMode=yes milab-kip-white@192.168.57.32"
/mnt/c/Windows/System32/OpenSSH/scp.exe -i "$KEY" dance.py milab-kip-white@192.168.57.32:kip/
```

Deploy = scp the changed files into `~/kip/`, then confirm with `md5sum` on both sides. User-service commands need `export XDG_RUNTIME_DIR=/run/user/$(id -u)` first. `sudo` on the robot needs a password: **the user types it themselves** — hand them a `-t` ssh command instead of running it.

## Running

```bash
# on the robot; stop the service first, only one program may use the motor bus
systemctl --user stop kip
cd ~/kip && timeout 60 python3 -u dance.py once groove   # one loop; styles: basic, groove
python3 dxl_bus.py                                        # read-only status dump of both motors
systemctl --user start kip
```

**Never run anything that moves the motors without asking the user first**, and verify output contains `torque on (verified)` and ends with `torque off (verified)`.

## Architecture

- `dxl_bus.py` — the whole driver (no Dynamixel SDK). Protocol 1.0 on `/dev/ttyAMA0` @ 57600. The bus is half-duplex through a 74HC244 buffer: **BCM GPIO18 HIGH = send, LOW = listen**, switched back LOW after a timed busy-wait of `len*10/baud + 100µs`. Do not replace this with `ser.flush()` — it returns too late and every reply is lost (looks like dead hardware). `REG` maps names to MX-28 control-table `(address, size)`.
- Status Return Level is 1: plain `write()` gets no reply and can be silently lost. Anything that matters goes through `write_verified()` (write, read back, retry).
- `dance.py` — motion library + CLI. Routines are data: lists of `(turn_frac, bow_frac, beats)` scaled by `STYLES[style] = (routine, turn_deg, bow_deg, beat_s)`; `sync_goals()` sends both motors in one SYNC_WRITE. `run()` enforces the safety pattern: temp check → verified speed/accel/goal/torque-on (raises if not confirmed) → slow rise to `UPRIGHT` → every goal clamped → `finally`: turn back to start, bow to `REST_BACK`, verified torque off. Keep new motion inside this pattern.
- `kip_idle.py` + `kip.service` — systemd **user** service: random-style 30 s dance, rest 20–60 s, cool-down at 60 °C, SIGTERM → clean rest. Logs to `~/kip/kip.log`. Linger is enabled (2026-12-20), so it starts at power-up without a login.
- Approved version: the git tag `groove-approved` (groove tested and approved on the robot 2026-12-03); restore with `git checkout groove-approved -- dance.py`. The robot keeps its own frozen copy in `~/kip/approved/`; don't edit it.
- Bring-up diagnostics (`probe_*.py`, `find_*.py` incl. the hand-measuring `find_limits.py`, `dxl_ping.py`) were deleted; recover them from the first commit with `git show 3248757:<file>`. Copies may still be in `~/kip/` on the robot.
- `shared/` — code for **both** robots (copied to each): `choreo.py` = the shared dance timeline (`pose_at`), `test_choreo.py` = its laptop test.
- `old-card/` — boot files from the original Butter SD card; removed, recover from commit `50f7e10`.
- `setup.sh` — one-time OS setup the user runs with sudo (UART freed via `miniuart-bt`, serial console off, venv).

## Hardware facts the code depends on

- ID 1 = turn (yaw), in **multi-turn mode** (CW = CCW limit = 4095) because KIP's front sits on the 0/4095 seam; positions are signed 16-bit, mask goals with `& 0xFFFF`.
- ID 2 = bow (pitch): forward = **lower** numbers, upright ≈ 3002, hand-measured safe range 1591–3179. With torque off KIP falls either folded forward (~1539) or leaning back (~3200), so rest at 3150.
- Moving Speed 0 = **full** speed (never send 0). Goal Acceleration (reg 73) 0 = unlimited and jolts rock the base: turn does the punchy moves, bow stays slow (accel 10).
- MX-28 temperature stop in code: 65 °C.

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
| KIP left folded forward (bow ~1541, below safe min) | Torque off with bow forward → it falls forward | Dance rises to upright first and ends at `REST_BACK` 3150 |
| `bow.py` (keyframe bows from photos) | Buggy; user deleted it | Back to `dance.py`; groove approved 2026-12-03 |
| `systemctl poweroff` over SSH fails | Needs interactive auth | User runs `ssh -t … "sudo poweroff"` themselves |

General lesson: when a device is silent, suspect timing/direction before hardware, and ask whether the lab has notes from a similar robot.

## kip6: the second robot

- `kip6-pi.local`, seen at 192.168.56.208 (DHCP, MAC e4:5f:01:21:3d:57). Raspberry Pi 4 Model B, Trixie, same Butter HAT + two MX-28s, with a camera.
- Login: user `kip6`, same key: `/mnt/c/Windows/System32/OpenSSH/ssh.exe -i $KEY -o BatchMode=yes kip6@192.168.56.208`. sudo needs the user's password.
- Code in `~/robot/`; a backup is in this repo at `kip6/robot/` (copied 2026-12-20, no .venv/log/photos) with `kip6/kip.service` and `kip6/setup_pi.sh`. Re-copy before editing if kip6 changed. Uses the Dynamixel SDK in `.venv`, with the same GPIO18 direction trick (`dxl_bus.ButterPortHandler`).
- User service `kip.service` (linger on) runs `kip_brain.py`: DANCING → camera sees a person 0.5 s → TURNING → HELLO (recorded `gestures/hello.json`) → DANCING. Sleeps 21:00–07:00, rests at 65 °C. Motion = software springs at 50 Hz, send-only SYNC_WRITE, motor acceleration set to 0.
- Calibration differs from white: turn ID 1 is **not** multi-turn (limits 980–3725), body ID 2 is 902–2463. Never run white's `dance.py` on it.
- `~/robot/kip.log` grows without rotation (~9 MB on 2026-12-20).

## Two-robot plan (in progress)

Ideas chosen: 1 synced dance, 4 kip6's hello triggers white's bow, 5 "conversation" (face each other, take turns, both look at a visitor). kip6 = conductor, white = follower that falls back to its solo loop if kip6 goes silent. Messages = small JSON over UDP (`shared/kip_link.py`), carrying intent only, never motor numbers. Each robot moves only its own motors, inside its own safety pattern.
- Timing: dances start at an agreed clock time (`start_at`), and both robots compute every move from that time with `choreo.pose_at` so errors don't add up. Wi-Fi delay was 14–174 ms.
- Repeated messages must be harmless: hellos carry an `id` (ignore duplicates), dance starts are resent with the same `start_at`.
- **The user's decision: hello takes precedence over everything**, including a duet, so white's dance must be interruptible between moves.
- Teaching mode: the user writes the core logic (`pose_at`, white's message rules, white's drift-free loop, the conductor's duet decision, the conversation state machine). Claude writes the plumbing and gives specs + laptop tests, and asks understanding questions.

Milestones: 0 back up kip6 + check clocks/latency → 1 `kip_link` heartbeats → 2 `pose_at` (user, laptop) → 3 shared hello → 4 synced dance → 5 conversation.

## Conventions

- Lab-owned: neutral names (robot/lab, not personal).
- Personal, per-laptop notes (key path, private files) go in `CLAUDE.local.md`, which is git-ignored. Never put personal details in this file or README.
