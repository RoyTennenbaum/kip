# Handoff: two KIPs on the lab network (2026-12-20)

Summary of a Claude Code desktop session, for continuing in another session (e.g. VS Code).
Full transcript: session `5164fbf3-01f2-408f-ab3b-00e84d151124` (`claude --resume 5164fbf3-01f2-408f-ab3b-00e84d151124`).

## KIP white (this repo's robot)

- `milab-kip-white` @ 192.168.57.32 (`milab-kip-white.local`), Pi 3 A+, MAC b8:27:eb:03:72:19.
- **Linger is now enabled** (user ran `sudo loginctl enable-linger milab-kip-white`), so `kip.service`
  (`kip_idle.py`) starts dancing at power-up without a login. Before, it only ran while someone was logged in.

## kip6 (second robot, not in this repo)

- `kip6-pi.local`, seen at 192.168.56.208 (DHCP), MAC e4:5f:01:21:3d:57. Raspberry Pi 4 Model B,
  Raspberry Pi OS 13 Trixie (2026-10-06 image). Identified by unplugging it and re-scanning.
- Login: user `kip6`. The user installed our key `C:\Users\<name>\.ssh\kip_ed25519`, so:
  ```bash
  /mnt/c/Windows/System32/OpenSSH/ssh.exe -i C:\\Users\\<name>\\.ssh\\kip_ed25519 -o BatchMode=yes kip6@192.168.56.208
  ```
  `kip6` is in the `sudo` group, but sudo needs the user's password: the user types it.
- Boot partition (read from its SD card): cloud-init `user-data` (hostname, user, password-only SSH, avahi),
  `network-config` (milab_idc), and `config.txt` with `enable_uart=1` + `dtoverlay=miniuart-bt`, plus serial console
  removed from `cmdline.txt`. Same bus setup as KIP white. `~/setup_pi.sh` did this, and installed picamera2 and OpenCV.
- Code: `~/robot/` (only copy, no git), Python `.venv` with `dynamixel_sdk`, mediapipe, OpenCV.
  - `kip_brain.py`, run by the user service `~/.config/systemd/user/kip.service` (linger on, runs at boot):
    DANCING → camera sees a person 0.5 s → TURNING → HELLO (recorded `gestures/hello.json`) → DANCING.
    Greeting re-arms after 5 s of empty view. Sleeps 21:00–07:00. Temperature rest at 65 °C, resumes at 55 °C.
    Motion is software springs at 50 Hz, send-only SYNC_WRITE, acceleration register set to 0 while running.
  - `kip_motors.py` / `dxl_bus.py`: SDK `PortHandler` subclass with the same GPIO18 direction + busy-wait trick.
  - Calibration differs from white: turn ID 1 **not** multi-turn, limits 980–3725. Body ID 2 902–2463.
    **Don't run white's `dance.py` on kip6 as-is.**
  - `kip.log` is about 9 MB, about 6,700 greetings since 2026-11-29, no rotation.

## Ideas for the two robots together (not started)

Easiest first: 1) synced dance (white's routines are fractions of each range, so they fit kip6; start at an agreed
time, because Wi-Fi delays reach about 170 ms); 2) canon (one beat behind); 3) tag-team with cool-down hand-off;
4) kip6 as the eyes for both: its greeting triggers white's hello; 5) "conversation", facing each other and nodding;
6) follow-the-leader / mirror; 7) shared bedtime.
Suggested first step: 1 + 4. Plan: small UDP/JSON messages over milab_idc, handled inside each robot's own main program
(only one process per motor bus), each robot falls back to its own behaviour if messages stop.
**Back up kip6's `~/robot/` to the laptop before editing it.**

## Rules (also in CLAUDE.md)

Never move motors on either robot without asking the user first. The user types every sudo password.
