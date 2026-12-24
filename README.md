# KIP robots

Code for MiLab's KIP robots. Each KIP is a Raspberry Pi with a Butter Robotics HAT driving two Dynamixel MX-28
servos: motor 1 turns KIP left/right, motor 2 bows it forward/back. The two robots are being taught to perform
together (synced dancing, a shared hello to visitors, a "conversation").

| Folder | Robot | What it runs | On the robot |
|---|---|---|---|
| [`kip1/`](kip1/README.md) | **kip1**: Pi 3 A+, `kip1` | dance all day in random styles, sleep at night | `~/kip/` |
| [`kip2/`](kip2/README.md) | **kip2**: Pi 4B with a camera, `kip2` | dance, notice a person, turn to them, say hello | `~/robot/` |
| [`shared/`](shared/) | both | code the two robots share (motor driver, dance moves and timeline, the messages between them) | its `.py` files, next to each robot's main program |

Inside each folder, the code that runs is at the top, `tests/` has the laptop tests and `setup/` the one-time setup
files. kip2 also has `vision/` (the camera and person detector), `tools/` (programs you run by hand) and `data/`
(the detector's model, the calibration and the recorded hello).

Each robot's folder has its own README with setup and everyday commands. The robots have different calibrations
and behaviours: **never copy one robot's files onto the other**. A robot gets its own folder plus `shared/`'s `.py` files.

The code is edited on a laptop and copied to the robots, where it runs; there's nothing to build. Robot commands
are for a Windows laptop on the lab Wi-Fi (`milab_idc`), using the built-in OpenSSH.

## Test the code on a laptop
```bash
python3 shared/tests/test_motors.py         # the motor driver, against pretend motors
python3 shared/tests/test_choreography.py   # the dance timeline
python3 kip1/tests/test_dance.py            # kip1's dances and its service
python3 kip2/tests/test_brain.py            # kip2's behaviour: dance, notice, turn, hello, sleep
python3 shared/tests/test_two_robots.py     # the shared hello, both robots at once (about 25 s)
```

## Safety
- Both robots start moving on their own at power-up (their `kip` service). Keep the area around them clear.
- Only one program may use a robot's motors at a time: stop the service before running anything else.
- Never pull the plug mid-dance: stop the service first, so the robot settles and relaxes its motors.

## Personal settings
Per-person notes (your SSH key's path, private files) go in `CLAUDE.local.md` or `.git/info/exclude`, which are
never pushed. Don't put passwords or personal details in tracked files.
