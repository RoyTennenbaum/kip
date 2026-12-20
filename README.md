# KIP (milab-kip-white) quick commands

Robot: Raspberry Pi 3 A+, `milab-kip-white` @ `192.168.57.32` on `milab_idc`.
Run these from **PowerShell** on the laptop. The SSH key is `~\.ssh\kip_ed25519`.

## Log in
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32
```

## Dance 🕺 (`dance.py`)
Styles: `basic` (sway, nods, look and bob, wiggle, dip) and `groove` (turn hits, freeze and surprise,
a two-way head roll, robot ticks, a shimmy and a bow finale; ~19 s per loop).
KIP first rises to upright, dances, then settles into a slight lean-back with torque off.
Run one groove loop from the laptop. This pauses the service, dances, then resumes the service:
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 'export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user stop kip; cd ~/kip && python3 dance.py once groove; systemctl --user start kip'
```
Other forms: `python3 dance.py 30 basic` (30 s of basic), `python3 dance.py 60 groove`.

**Approved version:** the groove dance was tested and approved on 2026-12-03. A frozen copy is kept at
`~/kip/approved/dance_2026-12-03_groove-approved.py` on the robot, and in the laptop repo as the git tag
`groove-approved` (`git checkout groove-approved -- dance.py` restores it there).
If an edit to `dance.py` goes wrong, restore it on the robot with:
```bash
cp ~/kip/approved/dance_2026-12-03_groove-approved.py ~/kip/dance.py
```

## Run on its own (`kip` service: 30 s dance in a random style, rest 20-60 s, repeat)
On the robot, after logging in:
```bash
export XDG_RUNTIME_DIR=/run/user/$(id -u)
systemctl --user stop kip       # stop (returns to rest pose, torque off)
systemctl --user start kip      # start again
systemctl --user status kip
tail -f ~/kip/kip.log           # live log
```

## One-time: start the service at boot without anyone logged in (asks for the robot password)
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -t -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "sudo loginctl enable-linger milab-kip-white && loginctl show-user milab-kip-white -p Linger"
```
It should print `Linger=yes`.

## Turn it off safely
1. If it's dancing, stop it first (`systemctl --user stop kip`). It goes back to rest and turns the motors off. Never pull the plug mid-dance, or it may flop forward.
2. Shut down the Pi (asks for the robot password):
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -t -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "sudo poweroff"
```
3. Wait about 30 s, until the green LED stops flickering, then unplug the 12 V supply.

When it's powered on again: without linger, it starts dancing about 10 s after someone logs in over SSH. With linger, it starts about 10 s after boot. Keep the area around it clear.

## Motor bus facts
Dynamixel MX-28 x2 on the Butter HAT: `/dev/ttyAMA0`, Protocol 1.0, 57600 baud.
ID 1 = turn (multi-turn mode), ID 2 = bow (forward = lower numbers, upright ~3002, safe 1591..3179).
The direction pin is GPIO18 (HIGH = send). Only one program may use the bus at a time.
