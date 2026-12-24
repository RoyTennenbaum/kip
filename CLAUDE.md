# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Code for MiLab's two lab-owned KIP robots. Each is a Raspberry Pi with a Butter Robotics HAT driving two Dynamixel MX-28 servos (ID 1 = turn, ID 2 = bow/body), on the lab Wi-Fi `milab_idc`. Code is edited on the laptop and **runs only on the robots**. There is no build or lint; checks are `python3 -m py_compile <file>` locally, laptop tests where they exist, then running on the robot.

| Folder | Robot | Deployed to | Details |
|---|---|---|---|
| `kip1/` | kip1, Pi 3 A+, `kip1` @ 192.168.57.32 | `~/kip/` | [kip1/CLAUDE.md](kip1/CLAUDE.md) |
| `kip2/` | kip2, Pi 4B + camera, `kip2` @ 192.168.56.208 (DHCP) | `~/robot/` | [kip2/CLAUDE.md](kip2/CLAUDE.md) |
| `shared/` | both | its `.py` files, next to each robot's main program | below |

Each of the three folders is laid out the same way: code that runs at the top, `tests/` (laptop only), `setup/` (one-time setup and the service file). kip2 also has `vision/` (camera, detector, pointing), `tools/` (programs run by hand) and `data/` (model, calibration, recorded gestures).

Names (rebranded 2026-12-20: KIP white → **kip1**, kip6 → **kip2**). The robots' **login usernames keep their old names on purpose**: `milab-kip-white` on kip1, `kip6` on kip2 (renaming the only admin account risks a lockout, and kip2's service hard-codes `/home/kip6/robot`). Hostnames are `kip1`/`kip2` (done 2026-12-20 with `shared/setup/set_hostname.sh`, verified to survive reboots: it also pins the name in cloud-init's `/etc/cloud/templates/hosts.debian.tmpl`, because cloud-init rewrites `/etc/hosts` from a cached old-name config at every boot). `kip1.local` / `kip2.local` resolve from the laptop's Windows ssh.exe and between the robots; the IPs below also still work. Old names remain in git history.

Deploy rule: a robot gets its own folder, with the same subfolders, **plus** `shared/*.py` directly next to its main program (so `import choreography` just works). Never copy one robot's files to the other: the calibrations and behaviours differ, and both have a `dance.py`. `tests/` stays on the laptop; `setup/` files go where each README says. Run all tests from the repo root: `for t in */tests/test_*.py; do python3 $t; done`.

## Reaching the robots

WSL cannot reach the lab network. Always use the Windows OpenSSH binaries from bash. `KEY` is the Windows path of the SSH key installed on both robots (`C:\Users\<name>\.ssh\kip_ed25519`); the real path for this laptop is in `CLAUDE.local.md`, if present.

```bash
KEY='C:\Users\<name>\.ssh\kip_ed25519'
KIP1="/mnt/c/Windows/System32/OpenSSH/ssh.exe -i $KEY -o BatchMode=yes milab-kip-white@192.168.57.32"
KIP2="/mnt/c/Windows/System32/OpenSSH/ssh.exe -i $KEY -o BatchMode=yes kip6@192.168.56.208"
/mnt/c/Windows/System32/OpenSSH/scp.exe -i "$KEY" "$(wslpath -w kip1/dance.py)" milab-kip-white@192.168.57.32:kip/   # Windows scp.exe needs a Windows path
```

Deploy = scp the changed files, then confirm with `md5sum` on both sides. User-service commands need `export XDG_RUNTIME_DIR=/run/user/$(id -u)` first. Both robots run a systemd **user** service called `kip` with linger on (starts at power-up). `sudo` on either robot needs a password: **the user types it themselves**, so hand them a `-t` ssh command instead of running it.

## Safety (both robots)

- **Never run anything that moves the motors without asking the user first.**
- Only one program may use a robot's motor bus: stop its `kip` service before running anything else that talks to the motors.
- Every motion lives inside that robot's safety pattern (verified torque-on, clamped goals, settle, verified torque-off); see each robot's CLAUDE.md.

## shared/

- `choreography.py`: the shared dance timeline. `pose_at(routine, beat_s, t)` (the user's code) says which move and target a robot should be at, t seconds after an agreed start. `tests/test_choreography.py` is its laptop test.
- `dxl_bus.py`: the motor bus driver (was kip1's). A motor alarm (overheating, overload, voltage, angle limit) keeps the reading and prints `MOTOR ALARM`, at most once a minute per motor and alarm; `bus.alarms` holds the latest bits, and `motors.stop_alarms(bus)` picks out the ones that mean "stop moving" (overheating, overload). `motors.py`: `Motors`, both motors with the safety rules built in (verified torque on/off, clamped goals, one-packet `send`, `health()` = the one temperature/alarm rule for both robots), plus `catch_stop_signals` / `finish_first`. Laptop tests: `shared/tests/test_motors.py`, `kip1/tests/test_dance.py` and `kip2/tests/test_brain.py`, all running the real code against the pretend motors and clock in `shared/tests/fake_motors.py`.
- `schedule.py`: the sleep hours both robots share (21:00–07:00).
- `stamped.py`: `stamp_output()` puts the date and time on every output line of both services, crash text included, so don't add stamps to messages.
- `tools/checkup.py` (laptop only, read-only): `python3 shared/tools/checkup.py [days]` reports both robots' service state, temperatures and problems from `kip.log`. It finds problems by their wording (`PROBLEMS`): when you add or reword an error message, update that list.
- `routines.py`: the dances as pure data (`BASIC`, `GROOVE`), in `choreography.py`'s format. Each robot scales them itself. Which way bow + leans is unconfirmed; see its docstring.
- **Neither robot has the refactored code yet.** In the repo both are fully on the shared code; the robots still run what they had on 2026-12-20. The first deploy is all at once per robot, with the user present: see "First deploy of the refactor" in each robot's CLAUDE.md. Copying `shared/dxl_bus.py` to kip2 on its own breaks its service.
- `kip_link.py`: `Link`, UDP/JSON messages between the robots (port 5005): "alive" every second, each hello sent 3 times with one id. Nothing in it waits, so it is safe in a motor loop. kip1's rules for the messages are the user's code, `kip1/follower.py`. kip2 sends a hello when it starts TURNING to a visitor (the user's choice: a head start for kip1), and kip1 bows after its current move. Laptop tests: `shared/tests/test_kip_link.py`, `kip1/tests/test_follower.py`, and `shared/tests/test_two_robots.py` (both real programs at once, real time, ~25 s).
- Only `dxl_bus.py` may import hardware libraries (serial, GPIO), and `fake_motors.py` stands in for those. Everything must test on the laptop.

## Two-robot plan (in progress)

Ideas chosen: 1 synced dance, 4 kip2's hello triggers kip1's bow, 5 "conversation" (face each other, take turns, both look at a visitor). kip2 = conductor, kip1 = follower that falls back to its solo loop if kip2 goes silent. Messages = small JSON over UDP (`shared/kip_link.py`), carrying intent only, never motor numbers. Each robot moves only its own motors, inside its own safety pattern.
- Timing: dances start at an agreed clock time (`start_at`), and both robots compute every move from that time with `choreography.pose_at`, so errors don't add up. Wi-Fi delay was 14–174 ms.
- Repeated messages must be harmless: hellos carry an `id` (ignore duplicates), dance starts are resent with the same `start_at`.
- **The user's decision: hello takes precedence over everything**, including a duet, so kip1's dance must be interruptible between moves.
- Teaching mode: the user writes the core logic (`pose_at`, kip1's message rules, kip1's drift-free loop, the conductor's duet decision, the conversation state machine). Claude writes the plumbing, gives specs + laptop tests, and asks understanding questions.

Milestones: 0 back up kip2 (done) + check clocks/latency → 1 `kip_link` heartbeats → 2 `pose_at` (user, laptop) → 3 shared hello → 4 synced dance → 5 conversation.

## Conventions

- Lab-owned: neutral names (robot/lab, not personal).
- Personal, per-laptop notes (key path, private files) go in `CLAUDE.local.md`, which is git-ignored. Never put personal details in tracked files.
- General lesson from bring-up: when a device is silent, suspect timing/direction before hardware, and ask whether the lab has notes from a similar robot.
