"""Find each joint's safe range by moving it by hand.

Run in your own terminal (it shows live numbers):
    ssh -t kip6@192.168.56.208 'cd ~/robot && .venv/bin/python find_limits.py'

Torque is switched OFF, so the joints move freely. Slowly move each joint by hand as far
as it can comfortably go in each direction: stop before it touches the body, strains a
cable, or makes the robot lean over. The lowest and highest positions seen are recorded.
Press Ctrl+C when done; the results are saved to ~/robot/limits_measured.json.
"""
import json
import time
from pathlib import Path

from dynamixel_sdk import PacketHandler, COMM_SUCCESS
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL

ADDR_TORQUE, ADDR_POSITION = 24, 36
IDS = (1, 2)
OUT = Path.home() / "robot" / "limits_measured.json"

port = ButterPortHandler()
port.openPort()
port.setBaudRate(BAUD)
pkt = PacketHandler(PROTOCOL)


def position(dxl_id):
    for _ in range(3):
        value, result, _ = pkt.read2ByteTxRx(port, dxl_id, ADDR_POSITION)
        if result == COMM_SUCCESS:
            return value
    return None


def deg(units):
    return units * 360 / 4096


for i in IDS:
    pkt.write1ByteTxOnly(port, i, ADDR_TORQUE, 0)      # make sure the joints are free

seen = {i: {"min": None, "max": None, "start": position(i)} for i in IDS}
print(__doc__.split("\n\n")[2])
print("\nRecording... (Ctrl+C to finish)\n")

try:
    while True:
        parts = []
        for i in IDS:
            p = position(i)
            if p is None:
                parts.append(f"ID{i}: ----")
                continue
            s = seen[i]
            s["min"] = p if s["min"] is None else min(s["min"], p)
            s["max"] = p if s["max"] is None else max(s["max"], p)
            parts.append(f"ID{i}: now {p:4d} ({deg(p):5.1f}°)  range {s['min']:4d}..{s['max']:4d}"
                         f" ({deg(s['max'] - s['min']):5.1f}° wide)")
        print("\r" + "   |   ".join(parts) + "   ", end="", flush=True)
        time.sleep(0.05)
except KeyboardInterrupt:
    pass
finally:
    port.release()

print("\n\nMeasured ranges:")
for i in IDS:
    s = seen[i]
    if s["min"] is not None:
        print(f"  ID {i}: {s['min']} .. {s['max']}  ({deg(s['min']):.1f}° .. {deg(s['max']):.1f}°), "
              f"started at {s['start']}")
OUT.write_text(json.dumps({"measured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                           "motors": {str(i): seen[i] for i in IDS}}, indent=2))
print(f"Saved to {OUT}")
