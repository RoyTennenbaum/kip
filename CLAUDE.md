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
- **With torque off, both KIPs stay in whatever position they are left in** (the user, 2026-12-27; kip1 was read at rest mid-path, pitch 2227, moving 0 ticks). They don't fall or go limp, so never ask the user to hold or support them, for measuring or for stopping a service.
- Every motion lives inside that robot's safety pattern (verified torque-on, clamped goals, settle, verified torque-off); see each robot's CLAUDE.md.

## Vocabulary (use exactly these words with the user, always)

Agreed 2026-12-27. Directions are the **robot's own**, never the viewer's, following the common robotics convention (ROS REP 103: x forward, y left, z up).

| Word | Meaning |
|---|---|
| **front** | the side KIP's face is on |
| **base** / **body** | the part that stands on the table / the part that moves on it |
| **yaw** (motor 1; "turn" in the code) | rotating left/right around the vertical axis. **Left = positive**: counterclockwise seen from above |
| **pitch** (motor 2; "bow" in the code) | tilting forward/backward. **Forward = positive**: face towards the floor |
| **rearmost** | the point on motor 2's path where the head is furthest back. Not a stop: past it the body goes down to low |
| **low** | the far end of motor 2's backward travel: the body has leaned back and then slid down as low as it goes, face still to the front |
| **upright** | body straight up, pitch 0° |
| **home** | yaw 0°: straight to the front, where visitors stand. Since 2026-12-31 KIP faces there only to greet (and kip1 to rest) |
| **hard stop** / **soft limit** | where the body physically can't go further / the slightly smaller limit the code obeys |
| **ticks** | the motor's raw position numbers, 4096 per full turn (1° = 11.4 ticks) |

Speak in degrees from upright/home with these signs. Pitch degrees are **motor 2's angle**, not the body's lean: a linkage turns it into one fixed path (forward lean, upright, back lean, down to low; same on both robots, see `kip1/CLAUDE.md`). Raw ticks: **yaw left = higher on both robots; pitch forward = higher on kip1, lower on kip2**. Both were hand-measured with the user on 2026-12-27; the tables are in each robot's CLAUDE.md, and the two pitch ranges match to within a degree.

## shared/

- `choreography.py`: the shared dance timeline. `pose_at(routine, beat_s, t)` (the user's code) says which move and target a robot should be at, t seconds after an agreed start. `tests/test_choreography.py` is its laptop test.
- `dxl_bus.py`: the motor bus driver (was kip1's). A motor alarm (overheating, overload, voltage, angle limit) keeps the reading and prints `MOTOR ALARM`, at most once a minute per motor and alarm; `bus.alarms` holds the latest bits, and `motors.stop_alarms(bus)` picks out the ones that mean "stop moving" (overheating, overload). `motors.py`: `Motors`, both motors with the safety rules built in (verified torque on/off, clamped goals, one-packet `send`, `health()` = the one temperature/alarm rule for both robots), plus `catch_stop_signals` / `finish_first`. Laptop tests: `shared/tests/test_motors.py`, `kip1/tests/test_dance.py` and `kip2/tests/test_brain.py`, all running the real code against the pretend motors and clock in `shared/tests/fake_motors.py`.
- `schedule.py`: the sleep hours both robots share (21:00–07:00).
- `stamped.py`: `stamp_output()` puts the date and time on every output line of both services, crash text included, so don't add stamps to messages.
- `tools/checkup.py` (laptop only, read-only): `python3 shared/tools/checkup.py [days]` reports both robots' service state, temperatures and problems from `kip.log`. It finds problems by their wording (`PROBLEMS`): when you add or reword an error message, update that list.
- `hello_bow.py`: kip2's recorded hello as degrees forward of where it starts (folded down), so kip1 makes the same one. `spring.py`: `Spring`, the glide toward a target that both robots use for it.
- `routines.py`: the dances as pure data (`BASIC`, `GROOVE`), in `choreography.py`'s format. Each robot scales them itself. Bow + = dip, - = rise, around the folded dance pose both robots share.
- **Both robots run the refactored code since 2026-12-27.** Always deploy `shared/*.py` together with the robot's own files: they depend on each other. kip2 keeps a copy of its old code in `~/robot-before-refactor`.
- `duet.py`: the dance both do together: `SETLIST` (the order of the songs), `target_at(part, t)` and the spring settings: `FEEL` for songs with the same moves for both (`SAME_FEEL`; one setting, so they lag equally), `CHARACTER` for the others (kip2 snaps, kip1 drifts). kip2 leads (`kip2/conductor.py`): together whenever kip1 is heard, and a `dance` message with `start_at` goes out every second. kip1 joins in `dance.py` `together()`. Both stream 50 goals a second, each worked out from the clock (NTP, a few ms apart when checked 2026-12-27). **Facing the front is only for greeting somebody** (the user, 2026-12-31, so that the attention feels personal; it replaces dancing around home): the middle of every dance, together or alone, is `AWAY_DEG` = 60° from home, towards the partner (`placement.py`). No song may go within 20° of the front (`test_duet.py`), a hello always does, and then both glide back.
- `songs.py`: the songs themselves, pure data. A song is built from lines (`song(line, ...)`), a line says what each robot does at the same time, and whoever finishes first stands still until the other is done, so parts always last equally long. Characters (the user's choice, 2026-12-31): **kip2 curious and lively** (short sharp moves, glances to the sides), **kip1 calm** (big slow moves, answers `LATE_S` = 1.5 s late). Made much stronger on 2026-12-31, because the user couldn't feel the first version. Shared dances: `STOP_AND_GO` (planned stalls), `ECHO` (kip1 1.3 s behind). Duets: `CURIOUS_AND_CALM`, `CALL_AND_ANSWER`. Conversations: `WILD_IDEA`, `SECRET` (written with `says()`, turns counted from the partner). They are songs like the others, so taking turns needs no extra messages. `test_duet.py` keeps turns under 155 deg/s for kip2 and 50 for kip1, and bows under 20 for both (fast bows rock the base).
- `placement.py`: where the robots stand: side by side, **kip1 on kip2's left** (the user, 2026-12-31); the 0.5 m between them and the visitor's 1.5 m are estimates. If they are moved, change it there and deploy to both.
- Looking at a visitor together: when kip2 starts turning to somebody it sends `look` with their direction (degrees from its home), and kip1 turns there too (`seen_from_kip1`, since it stands elsewhere), then both bow. The hello carries the direction as well, in case every `look` got lost: then kip1 turns while it bows. No hello within 3.5 s: kip1 dances on. The same when kip1 dances alone.
- `kip_link.py`: `Link`, UDP/JSON messages between the robots (port 5005): "alive" every second, each hello sent 3 times with one id. Nothing in it waits, so it is safe in a motor loop. kip1's rules for the messages are the user's code, `kip1/follower.py`. kip2 sends a hello the moment its own HELLO starts, and kip1 drops its move and bows at once (the user's decision 2026-12-27 after watching both: they should greet together; it replaces "finish the current move first"). Laptop tests: `shared/tests/test_kip_link.py`, `kip1/tests/test_follower.py`, and `shared/tests/test_two_robots.py` (both real programs at once, real time, ~25 s).
- Only `dxl_bus.py` may import hardware libraries (serial, GPIO), and `fake_motors.py` stands in for those. Everything must test on the laptop.

## Two-robot plan (all steps built)

Ideas chosen: 1 synced dance, 4 kip2's hello triggers kip1's bow, 5 "conversation" (face each other, take turns, both look at a visitor). kip2 = conductor, kip1 = follower that falls back to its solo loop if kip2 goes silent. Messages = small JSON over UDP (`shared/kip_link.py`), carrying intent only, never motor numbers. Each robot moves only its own motors, inside its own safety pattern.
- Timing: dances start at an agreed clock time (`start_at`), and both robots compute every move from that time with `choreography.pose_at`, so errors don't add up. Wi-Fi delay was 14–174 ms.
- Repeated messages must be harmless: hellos carry an `id` (ignore duplicates), dance starts are resent with the same `start_at`.
- **The user's decision: hello takes precedence over everything**, including a duet, so kip1's dance is interruptible at any moment.
- Working mode (the user, 2026-12-27; replaces "the user writes the core logic"): **Claude writes all the code**, no TODOs or exercises. Then explain it thoroughly: point to the important sections, the big picture, and a bit about the syntax. `pose_at` and `kip1/follower.py` were written by the user.

Milestones: 0 back up kip2 (done) + check clocks/latency → 1 `kip_link` heartbeats → 2 `pose_at` (user, laptop) → 3 shared hello (done 2026-12-27: 4 visits, both robots greeted in the same second each time) → 4 synced dance (done 2026-12-27: both dance the same setlist together, tried on the robots) → 4b remastered dances: **the user wants each robot to have its own part with its own "personality", in sync, plus one or two shared dances that are the same for both, with planned delays or stalls** (done 2026-12-31) → 5 conversation (done 2026-12-31: `WILD_IDEA`, `SECRET`, and both look at a visitor). 4b and 5 are installed on both robots and pass the laptop tests; how they look on the robots is still for the user to judge.

## Conventions

- Lab-owned: neutral names (robot/lab, not personal).
- Personal, per-laptop notes (key path, private files) go in `CLAUDE.local.md`, which is git-ignored. Never put personal details in tracked files.
- General lesson from bring-up: when a device is silent, suspect timing/direction before hardware, and ask whether the lab has notes from a similar robot.
