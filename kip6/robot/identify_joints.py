"""Find out what each of KIP's motors does: you watch, it wiggles, you answer.

Run in your own terminal (it asks questions):
    ssh -t kip6@192.168.56.208 'cd ~/robot && .venv/bin/python identify_joints.py'

Each motor in turn wiggles ~12 degrees each way around where it is now, slowly, 2 times,
then goes back and relaxes. Answers are saved to ~/robot/joint_roles.json.
"""
import json
import math
import time
from pathlib import Path

from dynamixel_sdk import PacketHandler, COMM_SUCCESS
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL

ADDR_CW, ADDR_CCW, ADDR_TORQUE, ADDR_GOAL, ADDR_SPEED, ADDR_POSITION = 6, 8, 24, 30, 32, 36
IDS = (1, 2)
SWING = 140            # ~12 degrees
OUT = Path.home() / "robot" / "joint_roles.json"
ROLES = {"t": "turn (left-right, like shaking your head 'no')",
         "n": "nod or lean (up-down / forward-back, like nodding 'yes')",
         "o": "something else"}

port = ButterPortHandler()
port.openPort()
port.setBaudRate(BAUD)
pkt = PacketHandler(PROTOCOL)


def read(dxl_id, addr, size=2):
    fn = pkt.read2ByteTxRx if size == 2 else pkt.read1ByteTxRx
    for _ in range(5):
        v, r, _ = fn(port, dxl_id, addr)
        if r == COMM_SUCCESS:
            return v
        time.sleep(0.02)
    raise RuntimeError(f"motor {dxl_id} didn't answer")


def write(dxl_id, addr, value, size=2):
    tx = pkt.write2ByteTxOnly if size == 2 else pkt.write1ByteTxOnly
    for _ in range(5):
        tx(port, dxl_id, addr, value)
        if read(dxl_id, addr, size) == value:
            return
    raise RuntimeError(f"motor {dxl_id} didn't take {value} at {addr}")


def wiggle(dxl_id):
    low, high = read(dxl_id, ADDR_CW), read(dxl_id, ADDR_CCW)
    home = max(low + SWING, min(high - SWING, read(dxl_id, ADDR_POSITION)))
    write(dxl_id, ADDR_SPEED, 40)                       # ~4.5 rpm, slow
    write(dxl_id, ADDR_GOAL, read(dxl_id, ADDR_POSITION))
    write(dxl_id, ADDR_TORQUE, 1, 1)
    try:
        for target in (home, home + SWING, home - SWING, home + SWING, home - SWING, home):
            write(dxl_id, ADDR_GOAL, target)
            t0 = time.time()
            while abs(read(dxl_id, ADDR_POSITION) - target) > 15 and time.time() - t0 < 4:
                time.sleep(0.05)
        return home
    finally:
        write(dxl_id, ADDR_TORQUE, 0, 1)


roles = {}
try:
    for dxl_id in IDS:
        input(f"\nWatch KIP closely. Press Enter to wiggle motor {dxl_id}...")
        home = wiggle(dxl_id)
        print("What did KIP do?")
        for k, v in ROLES.items():
            print(f"  {k} = {v}")
        answer = ""
        while answer not in ROLES:
            answer = input("Your answer (t / n / o): ").strip().lower()[:1]
        note = input("Anything else you noticed (optional, Enter to skip): ").strip()
        roles[str(dxl_id)] = {"role": ROLES[answer].split(" (")[0], "note": note, "position": home}
finally:
    for dxl_id in IDS:
        pkt.write1ByteTxOnly(port, dxl_id, ADDR_TORQUE, 0)
    port.release()

OUT.write_text(json.dumps(roles, indent=2))
print(f"\nSaved to {OUT}:\n{json.dumps(roles, indent=2)}")
