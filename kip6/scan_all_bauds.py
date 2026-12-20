"""Scan every Dynamixel baud rate (Protocol 1.0 and 2.0) on /dev/ttyAMA0.

GPIO18 turned out to drive the robot's blue activity LED, so this scan leaves it alone
and assumes the HAT switches the bus direction by itself.
Run on the Pi:  ~/robot/.venv/bin/python ~/robot/scan_all_bauds.py
"""
from dynamixel_sdk import PortHandler, PacketHandler, COMM_SUCCESS

BAUDS = [57600, 1000000, 115200, 9600, 19200, 200000, 250000, 400000, 500000,
         2000000, 2250000, 2500000, 3000000]

port = PortHandler("/dev/ttyAMA0")
port.openPort()
for baud in BAUDS:
    if not port.setBaudRate(baud):
        print(f"{baud:>8}: Pi can't use this speed")
        continue
    for proto in (1.0, 2.0):
        packet = PacketHandler(proto)
        hits = [i for i in range(253) if packet.ping(port, i)[1] == COMM_SUCCESS]
        print(f"{baud:>8} baud, protocol {proto}: {hits or 'none'}", flush=True)
        if hits:
            port.closePort()
            raise SystemExit(0)
port.closePort()
print("No motor answered at any speed.")
