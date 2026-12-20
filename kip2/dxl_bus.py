"""Dynamixel bus on the Butter Robotics HAT.

The HAT has one half-duplex data line for the motors. BCM GPIO18 (header pin 12)
picks the direction, as Butter's PiSerialCommunication did:
    HIGH = Pi is sending, LOW = Pi is listening (default).

Use ButterPortHandler anywhere the Dynamixel SDK wants a PortHandler.
"""
import time

import lgpio
from dynamixel_sdk import PortHandler

PORT = "/dev/ttyAMA0"
BAUD = 57600          # Butter's bus speed for the MX-28s
PROTOCOL = 1.0        # MX-28AT with Butter's firmware ("REV_ONE")
DIR_PIN = 18          # BCM numbering


class ButterPortHandler(PortHandler):
    def __init__(self, port_name=PORT, dir_pin=DIR_PIN):
        super().__init__(port_name)
        self.dir_pin = dir_pin
        self.chip = lgpio.gpiochip_open(0)
        lgpio.gpio_claim_output(self.chip, dir_pin, 0)   # start listening

    # Extra time after the last byte before switching to listen. 50-800 us all work;
    # don't use ser.flush() here: it can return milliseconds late and miss the reply.
    SWITCH_MARGIN_S = 100e-6

    def writePort(self, packet):
        tx_time = len(packet) * 10 / self.baudrate + self.SWITCH_MARGIN_S   # 8N1 = 10 bits/byte
        lgpio.gpio_write(self.chip, self.dir_pin, 1)     # talk
        try:
            t0 = time.perf_counter()
            written = self.ser.write(packet)
            while time.perf_counter() - t0 < tx_time:    # busy-wait the exact send time (as Butter did)
                pass
        finally:
            # Always go back to listening, even if Ctrl+C / a stop signal lands mid-send;
            # otherwise the Pi stays "talking" and can't hear any later replies.
            lgpio.gpio_write(self.chip, self.dir_pin, 0)
        return written

    # Note: the SDK's setBaudRate() calls closePort() and reopens the port,
    # so the GPIO stays claimed until release() is called.
    def release(self):
        """Close the serial port and free GPIO18 (leaves the bus listening)."""
        self.closePort()
        lgpio.gpio_write(self.chip, self.dir_pin, 0)
        lgpio.gpiochip_close(self.chip)
