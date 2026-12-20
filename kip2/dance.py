"""KIP dance: a ~25 second routine for the two MX-28s (IDs 1 and 2).

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/dance.py
Ctrl+C stops it safely (the robot glides back to where it started, then relaxes).

Safety: every move stays within +/- MAX_SWING of the pose the robot starts in,
motion is smooth (sine waves with fade in/out), and torque is switched off at the end.
"""
import math
import signal
import time

from dynamixel_sdk import PacketHandler, GroupSyncWrite, COMM_SUCCESS
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL

ADDR_TORQUE, ADDR_GOAL, ADDR_SPEED, ADDR_POSITION, ADDR_TEMP = 24, 30, 32, 36, 43
IDS = (1, 2)
MAX_SWING = 280          # never more than ~25 degrees from the start pose
DANCE_SPEED = 300        # ~34 rpm cap while dancing (0.114 rpm per unit)
GENTLE_SPEED = 40        # ~4.5 rpm for getting back home
RATE_HZ = 50
BEAT = 0.5               # 120 beats per minute

port = ButterPortHandler()
port.openPort()
port.setBaudRate(BAUD)
pkt = PacketHandler(PROTOCOL)
goals = GroupSyncWrite(port, pkt, ADDR_GOAL, 2)   # one packet moves both motors at once


def read(dxl_id, addr, size=2, tries=3):
    fn = pkt.read2ByteTxRx if size == 2 else pkt.read1ByteTxRx
    for _ in range(tries):                    # an occasional reply gets lost; just ask again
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


# --- the choreography: each move gives an offset (in motor units) per motor over time ---
def nod(t):        # motor 2 bobs on the beat, motor 1 stays
    return {1: 0, 2: 160 * math.sin(2 * math.pi * t / (2 * BEAT))}


def sway(t):       # big slow side-to-side on motor 1, motor 2 leans against it
    s = math.sin(2 * math.pi * t / (4 * BEAT))
    return {1: 240 * s, 2: -120 * s}


def groove(t):     # both together, motor 2 twice as fast
    return {1: 180 * math.sin(2 * math.pi * t / (2 * BEAT)),
            2: 140 * math.sin(2 * math.pi * t / BEAT)}


def wiggle(t):     # quick little shimmy
    return {1: 70 * math.sin(2 * math.pi * t / (BEAT / 2)),
            2: 70 * math.sin(2 * math.pi * t / (BEAT / 2) + math.pi / 2)}


def bow(t):        # slow dip and come back up for the finish
    return {1: 0, 2: 250 * math.sin(math.pi * min(t / (4 * BEAT), 1.0))}


ROUTINE = [("nod", nod, 8), ("sway", sway, 8), ("groove", groove, 8),
           ("wiggle", wiggle, 4), ("sway", sway, 4), ("bow", bow, 4)]   # durations in beats


def fade(t, length, edge=0.4):
    """0 -> 1 -> 0 envelope so every move starts and ends smoothly."""
    return min(1.0, t / edge, (length - t) / edge) if length > 2 * edge else 1.0


def perform(home):
    period = 1.0 / RATE_HZ
    for name, move, beats in ROUTINE:
        length = beats * BEAT
        print(f"  {name}", flush=True)
        start = time.perf_counter()
        while (t := time.perf_counter() - start) < length:
            k = fade(t, length) if name != "bow" else 1.0
            offsets = move(t)
            send_goals({i: home[i] + max(-MAX_SWING, min(MAX_SWING, k * offsets[i])) for i in IDS})
            time.sleep(max(0.0, period - (time.perf_counter() - start - t)))


def stop_on_sigterm(signum, frame):
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, stop_on_sigterm)
signal.signal(signal.SIGINT, signal.default_int_handler)   # works even when started in the background

limits.update({i: (read(i, 6), read(i, 8)) for i in IDS})   # CW / CCW angle limits
start = {i: read(i, ADDR_POSITION) for i in IDS}
# A relaxed joint can drift past its limit; then dance around the nearest limit instead.
home = {i: max(limits[i][0], min(limits[i][1], start[i])) for i in IDS}
temps = {i: read(i, ADDR_TEMP, 1) for i in IDS}
print(f"Start pose {start}, temperatures {temps} C")
if max(temps.values()) >= 65:
    raise SystemExit("A motor is too warm to dance (65 C or more). Let it cool down first.")
if home != start:
    print(f"Outside the joint limits; gliding to {home} first")

try:
    for i in IDS:
        write(i, ADDR_SPEED, GENTLE_SPEED)     # slow while getting into position
        write(i, ADDR_GOAL, home[i])
        write(i, ADDR_TORQUE, 1, size=1)
    deadline = time.time() + 8
    while time.time() < deadline and any(read(i, 46, 1) for i in IDS):   # 46 = Moving
        time.sleep(0.1)
    for i in IDS:
        write(i, ADDR_SPEED, DANCE_SPEED)
    print("Dancing!")
    perform(home)
except KeyboardInterrupt:
    print("Stopping...")
finally:
    signal.signal(signal.SIGINT, signal.SIG_IGN)     # don't let a second stop signal cut the cleanup short
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    for i in IDS:                              # glide home, then relax
        try:
            write(i, ADDR_SPEED, GENTLE_SPEED)
        except RuntimeError as err:
            print(f"warning: {err}")
    send_goals(home)
    time.sleep(1.5)
    for i in IDS:
        try:
            write(i, ADDR_TORQUE, 0, size=1)
        except RuntimeError as err:
            print(f"WARNING: {err} - check motor {i} by hand")
    try:
        end = {i: read(i, ADDR_POSITION) for i in IDS}
        temps = {i: read(i, ADDR_TEMP, 1) for i in IDS}
        print(f"Back to {end} (started at {home}), temperatures {temps} C, torque off")
    except RuntimeError as err:
        print(f"warning: {err}")
    port.release()
