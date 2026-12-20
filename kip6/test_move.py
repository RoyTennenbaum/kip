"""Small, slow test move: each motor turns ~10 degrees toward its middle and back,
one motor at a time, then torque is switched off again.

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/test_move.py
"""
import time

from dynamixel_sdk import PacketHandler, COMM_SUCCESS
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL

ADDR_TORQUE, ADDR_GOAL, ADDR_SPEED = 24, 30, 32
ADDR_POSITION, ADDR_MOVING = 36, 46
STEP = 114           # ~10 degrees (4096 units per turn)
SPEED = 30           # ~3.4 rpm (0.114 rpm per unit), slow
IDS = [1, 2]

port = ButterPortHandler()
port.openPort()
port.setBaudRate(BAUD)
pkt = PacketHandler(PROTOCOL)


def check(result, error, what):
    if result != COMM_SUCCESS:
        raise RuntimeError(f"{what}: {pkt.getTxRxResult(result)}")
    if error:
        raise RuntimeError(f"{what}: motor error {pkt.getRxPacketError(error)}")


def write(dxl_id, addr, value, size, what):
    """These motors use Status Return Level 1: they don't answer writes.
    So send without waiting for a reply, then read the value back to confirm."""
    tx = pkt.write1ByteTxOnly if size == 1 else pkt.write2ByteTxOnly
    rx = pkt.read1ByteTxRx if size == 1 else pkt.read2ByteTxRx
    tx(port, dxl_id, addr, value)
    got, result, error = rx(port, dxl_id, addr)
    check(result, error, what)
    if got != value:
        raise RuntimeError(f"{what}: wrote {value}, motor has {got}")


def position(dxl_id):
    value, result, error = pkt.read2ByteTxRx(port, dxl_id, ADDR_POSITION)
    check(result, error, f"read position of {dxl_id}")
    return value


def go_to(dxl_id, goal, timeout=6.0):
    write(dxl_id, ADDR_GOAL, goal, 2, f"set goal of {dxl_id}")
    start = time.time()
    time.sleep(0.2)
    while time.time() - start < timeout:
        moving, result, error = pkt.read1ByteTxRx(port, dxl_id, ADDR_MOVING)
        if result == COMM_SUCCESS and not moving:
            break
        time.sleep(0.05)
    return position(dxl_id)


try:
    for dxl_id in IDS:
        start = position(dxl_id)
        target = start - STEP if start > 2048 else start + STEP     # always toward the middle
        write(dxl_id, ADDR_SPEED, SPEED, 2, f"set speed of {dxl_id}")
        write(dxl_id, ADDR_GOAL, start, 2, f"hold {dxl_id}")          # no jump on torque-on
        write(dxl_id, ADDR_TORQUE, 1, 1, f"torque on {dxl_id}")
        reached = go_to(dxl_id, target)
        back = go_to(dxl_id, start)
        write(dxl_id, ADDR_TORQUE, 0, 1, f"torque off {dxl_id}")
        print(f"ID {dxl_id}: start {start} -> target {target}, reached {reached} -> back {back}", flush=True)
        time.sleep(0.5)
finally:
    for dxl_id in IDS:                       # never leave torque on
        pkt.write1ByteTxOnly(port, dxl_id, ADDR_TORQUE, 0)
    port.release()
