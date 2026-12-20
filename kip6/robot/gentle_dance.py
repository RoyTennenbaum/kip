"""KIP gentle dance, looping until stopped.

Calmer than dance.py so the robot doesn't tip over: slower tempo (80 bpm), smaller
swings, no fast shimmies, and the motors' own acceleration limit switched on.

Run on the Pi:     ~/robot/.venv/bin/python ~/robot/gentle_dance.py
Stop it:           Ctrl+C, or from anywhere:  pkill -f gentle_dance.py
Either way the robot glides back to where it started and relaxes.
It also stops by itself if a motor reaches 65 C.
"""
import math
import signal
import time

from dynamixel_sdk import PacketHandler, GroupSyncWrite, COMM_SUCCESS
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL

ADDR_TORQUE, ADDR_GOAL, ADDR_SPEED, ADDR_POSITION, ADDR_TEMP = 24, 30, 32, 36, 43
ADDR_MOVING = 46
ADDR_GOAL_ACCEL = 73     # MX-28: 0 = no limit, 1 unit = 8.583 deg/s^2
IDS = (1, 2)
MAX_SWING = 220          # never more than ~19 degrees from the start pose
DANCE_SPEED = 150        # ~17 rpm cap
GENTLE_SPEED = 40        # ~4.5 rpm for getting back home
ACCEL_LIMIT = 20         # ~170 deg/s^2: keeps starts and stops soft
MAX_TEMP = 65
RATE_HZ = 50
BEAT = 0.75              # 80 beats per minute

port = ButterPortHandler()
port.openPort()
port.setBaudRate(BAUD)
pkt = PacketHandler(PROTOCOL)
goals = GroupSyncWrite(port, pkt, ADDR_GOAL, 2)


def read(dxl_id, addr, size=2, tries=3):
    fn = pkt.read2ByteTxRx if size == 2 else pkt.read1ByteTxRx
    for _ in range(tries):
        value, result, error = fn(port, dxl_id, addr)
        if result == COMM_SUCCESS:
            return value
        time.sleep(0.01)
    raise RuntimeError(f"motor {dxl_id} didn't answer: {pkt.getTxRxResult(result)}")


def write(dxl_id, addr, value, size=2, tries=5):
    # Status Return Level 1: motors don't confirm writes, so send, read back, and resend if lost.
    tx = pkt.write2ByteTxOnly if size == 2 else pkt.write1ByteTxOnly
    for _ in range(tries):
        tx(port, dxl_id, addr, value)
        try:
            if read(dxl_id, addr, size) == value:
                return
        except RuntimeError:
            pass
        time.sleep(0.02)
    raise RuntimeError(f"motor {dxl_id} didn't take value {value} at address {addr}")


limits = {}   # filled at startup from each motor's stored angle limits


def send_goals(positions):
    goals.clearParam()
    for dxl_id, pos in positions.items():
        low, high = limits.get(dxl_id, (0, 4095))
        pos = max(low, min(high, int(round(pos))))   # motors reject goals outside their limits
        goals.addParam(dxl_id, [pos & 0xFF, pos >> 8])
    goals.txPacket()


# --- gentle moves: offsets (motor units) per motor over time; all start and end at 0 ---
def wave(t, amplitude, beats, phase=0.0):
    return amplitude * math.sin(2 * math.pi * t / (beats * BEAT) + phase)


def breathe(t):    # slow, small rise and fall, like the robot is breathing
    return {1: 0, 2: wave(t, 60, 4)}


def nod(t):        # soft nod every two beats
    return {1: 0, 2: wave(t, 100, 2)}


def sway(t):       # slow side to side, motor 2 leaning the other way
    return {1: wave(t, 180, 8), 2: wave(t, -70, 8)}


def look(t):       # turn one way, then the other, with a small nod at each side
    return {1: wave(t, 150, 8), 2: wave(t, 50, 4)}


def bow(t):        # slow dip and back up
    return {1: 0, 2: 160 * math.sin(math.pi * min(t / (4 * BEAT), 1.0))}


ROUTINE = [("breathe", breathe, 8), ("nod", nod, 8), ("sway", sway, 16),
           ("look", look, 16), ("nod", nod, 4), ("bow", bow, 4)]   # durations in beats


def fade(t, length, edge=0.6):
    return min(1.0, t / edge, (length - t) / edge) if length > 2 * edge else 1.0


def perform_once(home):
    period = 1.0 / RATE_HZ
    for name, move, beats in ROUTINE:
        length = beats * BEAT
        start = time.perf_counter()
        while (t := time.perf_counter() - start) < length:
            k = 1.0 if name == "bow" else fade(t, length)
            offsets = move(t)
            send_goals({i: home[i] + max(-MAX_SWING, min(MAX_SWING, k * offsets[i])) for i in IDS})
            time.sleep(max(0.0, period - (time.perf_counter() - start - t)))


def stop_on_sigterm(signum, frame):
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, stop_on_sigterm)
# Programs started in the background inherit "ignore Ctrl+C"; turn it back on so pkill -INT works.
signal.signal(signal.SIGINT, signal.default_int_handler)

limits.update({i: (read(i, 6), read(i, 8)) for i in IDS})   # CW / CCW angle limits
start = {i: read(i, ADDR_POSITION) for i in IDS}
# A relaxed joint can drift past its limit; then dance around the nearest limit instead.
home = {i: max(limits[i][0], min(limits[i][1], start[i])) for i in IDS}
original_accel = {i: read(i, ADDR_GOAL_ACCEL, 1) for i in IDS}
print(f"Start pose {start}, temperatures { {i: read(i, ADDR_TEMP, 1) for i in IDS} } C", flush=True)
if home != start:
    print(f"Outside the joint limits; gliding to {home} first", flush=True)

try:
    for i in IDS:
        write(i, ADDR_SPEED, GENTLE_SPEED)     # slow while getting into position
        write(i, ADDR_GOAL_ACCEL, ACCEL_LIMIT, size=1)
        write(i, ADDR_GOAL, home[i])
        write(i, ADDR_TORQUE, 1, size=1)
    deadline = time.time() + 8
    while time.time() < deadline and any(read(i, ADDR_MOVING, 1) for i in IDS):
        time.sleep(0.1)
    for i in IDS:
        write(i, ADDR_SPEED, DANCE_SPEED)
    loop = 0
    while True:
        temps = {i: read(i, ADDR_TEMP, 1) for i in IDS}
        if max(temps.values()) >= MAX_TEMP:
            print(f"Stopping: motors are warm {temps} C", flush=True)
            break
        loop += 1
        print(f"{time.strftime('%H:%M:%S')} loop {loop}, temperatures {temps} C", flush=True)
        perform_once(home)
except KeyboardInterrupt:
    print("Stopping...", flush=True)
finally:
    signal.signal(signal.SIGINT, signal.SIG_IGN)     # don't let a second stop signal cut the cleanup short
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    for i in IDS:                              # glide home, then relax
        try:
            write(i, ADDR_SPEED, GENTLE_SPEED)
        except RuntimeError as err:
            print(f"warning: {err}", flush=True)
    send_goals(home)
    time.sleep(2.0)
    for i in IDS:
        for addr, value in ((ADDR_TORQUE, 0), (ADDR_GOAL_ACCEL, original_accel[i])):
            try:
                write(i, addr, value, size=1)
            except RuntimeError as err:
                print(f"WARNING: {err} - check motor {i} by hand", flush=True)
    try:
        end = {i: read(i, ADDR_POSITION) for i in IDS}
        print(f"Back to {end} (started at {home}), torque off", flush=True)
    except RuntimeError as err:
        print(f"warning: {err}", flush=True)
    port.release()
