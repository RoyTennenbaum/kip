# kip1

Raspberry Pi 3 A+, hostname `kip1`, last-known address `192.168.57.32` on the lab Wi-Fi
(if it changed, use `kip1.local`). It runs `kip_idle.py`: it dances without breaks from 07:00 to 21:00, in random
styles, bows hello when kip2 sees a visitor, and sleeps at night (`shared/schedule.py`, the same hours for both robots). Its code goes in `~/kip/` on the robot, all in one folder (`tests/` stays on the laptop).

Commands below are for **PowerShell on a Windows laptop** on the lab Wi-Fi, run from this `kip1` folder of the repo.

## Set up from scratch

### 1. An SSH key on the laptop (once)
```powershell
ssh-keygen -t ed25519 -f $HOME\.ssh\kip_ed25519
Get-Content $HOME\.ssh\kip_ed25519.pub      # the line to give the robot in step 2
```

### 2. Flash the SD card
With Raspberry Pi Imager: **Raspberry Pi OS Lite (64-bit)**, then in the settings:
- hostname `kip1`, a username (the commands below assume `milab-kip-white`) and a password
- Wi-Fi: the lab network
- SSH: on, "allow public-key authentication only", and paste the **whole** `ssh-ed25519 AAAA…` line
  from step 1. Not the `SHA256:…` fingerprint: the robot can't use that, and key login will be refused.

### 3. Copy the code and run the OS setup (once, about 20 min)
```powershell
cd <repo>\kip1
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "mkdir -p ~/kip ~/.config/systemd/user"
& "C:\Windows\System32\OpenSSH\scp.exe" -i $HOME\.ssh\kip_ed25519 dance.py kip_idle.py follower.py ..\shared\choreography.py ..\shared\duet.py ..\shared\dxl_bus.py ..\shared\hello_bow.py ..\shared\kip_link.py ..\shared\motors.py ..\shared\placement.py ..\shared\routines.py ..\shared\schedule.py ..\shared\songs.py ..\shared\spring.py ..\shared\stamped.py milab-kip-white@192.168.57.32:kip/
& "C:\Windows\System32\OpenSSH\scp.exe" -i $HOME\.ssh\kip_ed25519 setup\kip.service milab-kip-white@192.168.57.32:.config/systemd/user/
& "C:\Windows\System32\OpenSSH\scp.exe" -i $HOME\.ssh\kip_ed25519 setup\setup.sh milab-kip-white@192.168.57.32:
& "C:\Windows\System32\OpenSSH\ssh.exe" -t -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "bash ~/setup.sh"
```
`setup.sh` asks for the robot password once. It updates the OS, frees the GPIO serial port for the motors
(`dtoverlay=miniuart-bt`, no serial login console), and reboots.

### 4. Check the motors answer (nothing moves)
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "cd ~/kip && python3 dxl_bus.py"
```
It should print the position and temperature of motors 1 and 2. If both are silent, read "Motor bus facts" below
before suspecting the hardware.

### 5. Start the service, and let it run at power-up
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 'export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user daemon-reload; systemctl --user enable --now kip'
& "C:\Windows\System32\OpenSSH\ssh.exe" -t -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "sudo loginctl enable-linger milab-kip-white && loginctl show-user milab-kip-white -p Linger"
```
The second command asks for the robot password and should print `Linger=yes`. Without linger the service only runs
while someone is logged in. **KIP starts moving about 10 s later**, so keep the area around it clear.

## Everyday use

### Log in
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32
```

### Dance once (`dance.py`)
Styles: `basic` (sway, nods, look and bob, wiggle, dip) and `groove` (turn hits, freeze and surprise,
a two-way head roll, robot ticks, a shimmy and a bow finale; ~19 s per loop).
KIP first glides to its dance pose (folded down, like kip2), dances, then goes back to it with torque off.
This pauses the service, dances one groove loop, then resumes the service:
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 'export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user stop kip; cd ~/kip && python3 dance.py once groove; systemctl --user start kip'
```
Other forms: `python3 dance.py 30 basic` (30 s of basic), `python3 dance.py 60 groove`.

**Approved version:** the groove dance was tested and approved on 2026-12-03. It's the git tag `groove-approved`
(in that commit the file was at the repo's top level; restore it with `git show groove-approved:dance.py > kip1/dance.py`
from the repo root in bash/WSL, not PowerShell, whose `>` changes the file's encoding), and the robot keeps a frozen copy:
```bash
cp ~/kip/approved/dance_2026-12-03_groove-approved.py ~/kip/dance.py
```
Today's `dance.py` makes the same moves more slowly and softly, and also stops if a motor reports overheating or overload.

### The `kip` service
On the robot, after logging in:
```bash
export XDG_RUNTIME_DIR=/run/user/$(id -u)
systemctl --user stop kip       # stop (returns to rest pose, torque off)
systemctl --user start kip      # start again
systemctl --user status kip
tail -f ~/kip/kip.log           # live log
```

### Deploy a change
The first time after the 2026-12-23 refactor, follow "First deploy of the refactor" in [CLAUDE.md](CLAUDE.md) instead:
several files have to change together. After that, copy the changed file into `~/kip/` (`dance.py` and `kip_idle.py` are
in this folder; the driver, motor code and moves are in `..\shared\`), check it arrived intact, then restart the service:
```powershell
& "C:\Windows\System32\OpenSSH\scp.exe" -i $HOME\.ssh\kip_ed25519 dance.py milab-kip-white@192.168.57.32:kip/
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "md5sum ~/kip/dance.py"
Get-FileHash -Algorithm MD5 dance.py
```

### Turn it off safely
1. If it's dancing, stop it first (`systemctl --user stop kip`). It goes back to rest and turns the motors off.
   Never pull the plug mid-dance, or it may flop forward.
2. Shut down the Pi (asks for the robot password):
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -t -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "sudo poweroff"
```
3. Wait about 30 s, until the green LED stops flickering, then unplug the 12 V supply.

## Motor bus facts
Dynamixel MX-28 x2 on the Butter HAT: `/dev/ttyAMA0`, Protocol 1.0, 57600 baud.
ID 1 = turn (multi-turn mode), ID 2 = bow (forward = higher numbers, upright 2936, safe 1598..3177).
The bus is half-duplex: GPIO18 HIGH = send, LOW = listen, switched back after a timed busy-wait (not
`ser.flush()`, which returns too late and makes the motors look dead). Only one program may use the bus at a time.
The numbers are kip1's: kip2 has a different calibration, so never run kip1's `dance.py` on kip2.
