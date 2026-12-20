# KIP robots

Code for MiLab's KIP robots: a Raspberry Pi with a Butter Robotics HAT driving two Dynamixel MX-28 servos
(ID 1 turns KIP left/right, ID 2 bows it forward/back).

| Folder | Robot | What runs |
|---|---|---|
| top level | **KIP white**: Pi 3 A+, hostname `milab-kip-white` | `kip_idle.py`: dance 30 s in a random style, rest 20–60 s, repeat |
| `kip6/` | **kip6**: Pi 4B with a camera, hostname `kip6-pi` | `kip_brain.py`: dance, notice a person, turn to them, say hello (a backup of the robot's `~/robot/`) |
| `shared/` | both | code the two robots will share for dancing together (in progress) |

The code is edited on a laptop and copied to the robot, where it runs. There's nothing to build.
Robot addresses in this file are the lab's (`milab_idc` Wi-Fi); `192.168.57.32` is KIP white's last-known
address. If it changed, use `milab-kip-white.local` instead.

Commands below are for **PowerShell on a Windows laptop** on the lab Wi-Fi.

## Set up from scratch

### 1. An SSH key on the laptop (once)
```powershell
ssh-keygen -t ed25519 -f $HOME\.ssh\kip_ed25519
Get-Content $HOME\.ssh\kip_ed25519.pub      # the line to give the robot in step 2
```

### 2. Flash the SD card
With Raspberry Pi Imager: **Raspberry Pi OS Lite (64-bit)**, then in the settings:
- hostname `milab-kip-white`, a username (the commands below assume `milab-kip-white`) and a password
- Wi-Fi: the lab network
- SSH: on, "allow public-key authentication only", and paste the **whole** `ssh-ed25519 AAAA…` line
  from step 1. Not the `SHA256:…` fingerprint: the robot can't use that, and key login will be refused.

### 3. Copy the code and run the OS setup (once, about 20 min)
```powershell
cd <this repo>
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 "mkdir -p ~/kip ~/.config/systemd/user"
& "C:\Windows\System32\OpenSSH\scp.exe" -i $HOME\.ssh\kip_ed25519 dance.py dxl_bus.py kip_idle.py milab-kip-white@192.168.57.32:kip/
& "C:\Windows\System32\OpenSSH\scp.exe" -i $HOME\.ssh\kip_ed25519 kip.service milab-kip-white@192.168.57.32:.config/systemd/user/
& "C:\Windows\System32\OpenSSH\scp.exe" -i $HOME\.ssh\kip_ed25519 setup.sh milab-kip-white@192.168.57.32:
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
KIP first rises to upright, dances, then settles into a slight lean-back with torque off.
This pauses the service, dances one groove loop, then resumes the service:
```powershell
& "C:\Windows\System32\OpenSSH\ssh.exe" -i $HOME\.ssh\kip_ed25519 milab-kip-white@192.168.57.32 'export XDG_RUNTIME_DIR=/run/user/$(id -u); systemctl --user stop kip; cd ~/kip && python3 dance.py once groove; systemctl --user start kip'
```
Other forms: `python3 dance.py 30 basic` (30 s of basic), `python3 dance.py 60 groove`.

**Approved version:** the groove dance was tested and approved on 2026-12-03. It's the git tag `groove-approved`
(`git checkout groove-approved -- dance.py` restores it in the repo), and the robot keeps a frozen copy:
```bash
cp ~/kip/approved/dance_2026-12-03_groove-approved.py ~/kip/dance.py
```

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
Copy the changed file into `~/kip/`, check it arrived intact, then restart the service:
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
ID 1 = turn (multi-turn mode), ID 2 = bow (forward = lower numbers, upright ~3002, safe 1591..3179).
The bus is half-duplex: GPIO18 HIGH = send, LOW = listen, switched back after a timed busy-wait (not
`ser.flush()`, which returns too late and makes the motors look dead). Only one program may use the bus at a time.
The numbers are KIP white's: kip6 has a different calibration, so never run white's `dance.py` on kip6.

## Personal settings
Per-person notes (your key's path, private files) go in `CLAUDE.local.md` or `.git/info/exclude`, which are never
pushed. Don't put passwords or personal details in tracked files.
