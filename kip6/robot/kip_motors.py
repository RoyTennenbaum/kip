"""Both of KIP's motors on the Butter HAT bus, in one place.

Facts learned the hard way (lessons 14-15):
- GPIO18 switches the half-duplex bus; dxl_bus.ButterPortHandler handles it.
- Status Return Level 1: writes are never confirmed, so important writes are read back.
- Reads can lose their reply (each costing ~50 ms) when the CPU is busy, so streaming
  loops only SEND goals; they never read.
- Angle limits are stored in each motor; goals are clamped to them here too.
"""
import time

from dynamixel_sdk import PacketHandler, GroupSyncWrite, COMM_SUCCESS
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL

TURN, BODY = 1, 2                  # motor 1 turns KIP left-right; motor 2 is the other joint
IDS = (TURN, BODY)
ADDR_CW, ADDR_CCW, ADDR_TORQUE, ADDR_GOAL, ADDR_SPEED, ADDR_POSITION = 6, 8, 24, 30, 32, 36
ADDR_TEMP, ADDR_MOVING, ADDR_GOAL_ACCEL = 43, 46, 73
TICKS_PER_DEG = 4096 / 360


class Motors:
    def __init__(self):
        self.port = ButterPortHandler()
        self.port.openPort()
        self.port.setBaudRate(BAUD)
        self.pkt = PacketHandler(PROTOCOL)
        self.sync = GroupSyncWrite(self.port, self.pkt, ADDR_GOAL, 2)
        self.limits = {i: (self.read(i, ADDR_CW), self.read(i, ADDR_CCW)) for i in IDS}
        self.original_accel = {i: self.read(i, ADDR_GOAL_ACCEL, 1) for i in IDS}

    # --- careful one-off access (startup, shutdown, recording with nothing else running) ---
    def read(self, dxl_id, addr, size=2, tries=6):
        fn = self.pkt.read2ByteTxRx if size == 2 else self.pkt.read1ByteTxRx
        for _ in range(tries):
            value, result, _ = fn(self.port, dxl_id, addr)
            if result == COMM_SUCCESS:
                return value
            time.sleep(0.005)
        raise RuntimeError(f"motor {dxl_id} didn't answer (address {addr})")

    def write(self, dxl_id, addr, value, size=2, tries=6):
        tx = self.pkt.write2ByteTxOnly if size == 2 else self.pkt.write1ByteTxOnly
        for _ in range(tries):
            tx(self.port, dxl_id, addr, value)
            try:
                if self.read(dxl_id, addr, size) == value:
                    return
            except RuntimeError:
                pass
        raise RuntimeError(f"motor {dxl_id} didn't take {value} at address {addr}")

    def positions(self):
        return {i: self.read(i, ADDR_POSITION) for i in IDS}

    def temperatures(self):
        return {i: self.read(i, ADDR_TEMP, 1) for i in IDS}

    def clamp(self, dxl_id, position):
        low, high = self.limits[dxl_id]
        return int(round(max(low, min(high, position))))

    def torque_on(self, speed_cap=400):
        """Hold the current pose, then switch torque on. Motion shaping is done in software."""
        here = self.positions()
        for i in IDS:
            self.write(i, ADDR_SPEED, speed_cap)
            self.write(i, ADDR_GOAL_ACCEL, 0, 1)
            self.write(i, ADDR_GOAL, self.clamp(i, here[i]))
            self.write(i, ADDR_TORQUE, 1, 1)
        return here

    def torque_off(self):
        """Relax both motors (confirmed), restore their acceleration setting. Never raises."""
        for i in IDS:
            for addr, value in ((ADDR_TORQUE, 0), (ADDR_GOAL_ACCEL, self.original_accel[i])):
                try:
                    self.write(i, addr, value, 1)
                except RuntimeError as err:
                    print(f"WARNING: {err} - check motor {i} by hand", flush=True)

    # --- streaming (50 Hz loops): send only, never read ---
    def send(self, goals):
        """Send goal positions for several motors in ONE packet (no reply, never blocks)."""
        self.sync.clearParam()
        for i, pos in goals.items():
            pos = self.clamp(i, pos)
            self.sync.addParam(i, [pos & 0xFF, pos >> 8])
        self.sync.txPacket()

    def close(self):
        self.port.release()
