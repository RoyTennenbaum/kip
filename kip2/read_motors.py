"""Read-only status of the robot's motors (nothing moves).

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/read_motors.py
"""
import math

from dynamixel_sdk import PacketHandler, COMM_SUCCESS
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL

# MX-28 Protocol 1.0 control table: (address, size)
FIELDS = {
    "model": (0, 2), "firmware": (2, 1), "baud_code": (4, 1), "return_delay": (5, 1),
    "cw_limit": (6, 2), "ccw_limit": (8, 2), "torque_on": (24, 1), "goal": (30, 2),
    "position": (36, 2), "speed": (38, 2), "load": (40, 2), "voltage": (42, 1),
    "temperature": (43, 1), "moving": (46, 1),
}
MODELS = {29: "MX-28", 360: "MX-12W", 311: "MX-64", 321: "MX-106"}

port = ButterPortHandler()
port.openPort()
port.setBaudRate(BAUD)
pkt = PacketHandler(PROTOCOL)


def read(dxl_id, name):
    addr, size = FIELDS[name]
    fn = {1: pkt.read1ByteTxRx, 2: pkt.read2ByteTxRx}[size]
    value, result, error = fn(port, dxl_id, addr)
    return value if result == COMM_SUCCESS else None


ids = [i for i in range(253) if pkt.ping(port, i)[1] == COMM_SUCCESS]
print(f"Motors found: {ids}\n")
for dxl_id in ids:
    v = {name: read(dxl_id, name) for name in FIELDS}
    pos = v["position"]
    print(f"ID {dxl_id}: {MODELS.get(v['model'], v['model'])}, firmware {v['firmware']}")
    if pos is not None:
        print(f"   position {pos} / 4095  ({pos * 360 / 4096:.1f} deg, {pos * 2 * math.pi / 4096:.3f} rad)")
    print(f"   limits {v['cw_limit']}..{v['ccw_limit']}, torque {'ON' if v['torque_on'] else 'off'}, "
          f"moving {v['moving']}")
    if v["voltage"] is not None:
        print(f"   {v['voltage'] / 10:.1f} V, {v['temperature']} C, return delay {v['return_delay'] * 2} us, "
              f"baud code {v['baud_code']}")
port.release()
