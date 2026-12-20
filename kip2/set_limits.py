"""Store each motor's angle limits (CW/CCW) in its permanent memory.

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/set_limits.py
Measured by hand on 2026-11-29 with find_limits.py, then pulled in ~5 degrees each side.
Afterwards the motors refuse goal positions outside these ranges.
To remove the limits again, set both motors to 0 .. 4095.
"""
import time

from dynamixel_sdk import PacketHandler, COMM_SUCCESS
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL

ADDR_CW_LIMIT, ADDR_CCW_LIMIT, ADDR_TORQUE = 6, 8, 24
LIMITS = {          # id: (lowest, highest) in motor units (0..4095)
    1: (1037, 3668),
    2: (959, 2406),
}

port = ButterPortHandler()
port.openPort()
port.setBaudRate(BAUD)
pkt = PacketHandler(PROTOCOL)


def read(dxl_id, addr, size=2):
    fn = pkt.read2ByteTxRx if size == 2 else pkt.read1ByteTxRx
    for _ in range(6):
        value, result, _ = fn(port, dxl_id, addr)
        if result == COMM_SUCCESS:
            return value
        time.sleep(0.05)                       # motor may still be busy saving
    raise RuntimeError(f"motor {dxl_id} didn't answer")


try:
    for dxl_id, (low, high) in LIMITS.items():
        if read(dxl_id, ADDR_TORQUE, 1):
            raise SystemExit(f"Motor {dxl_id} has torque on; limits can only be changed with torque off.")
        for addr, value in ((ADDR_CW_LIMIT, low), (ADDR_CCW_LIMIT, high)):
            for _ in range(5):                 # writes aren't confirmed, so resend until it reads back
                pkt.write2ByteTxOnly(port, dxl_id, addr, value)
                time.sleep(0.2)                # give the permanent memory time to save
                if read(dxl_id, addr) == value:
                    break
        got = (read(dxl_id, ADDR_CW_LIMIT), read(dxl_id, ADDR_CCW_LIMIT))
        status = "OK" if got == (low, high) else "MISMATCH"
        print(f"ID {dxl_id}: limits now {got[0]} .. {got[1]}  (wanted {low} .. {high})  {status}")
finally:
    port.release()
