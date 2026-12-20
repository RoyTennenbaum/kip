"""Find Dynamixel motors on the Pi's serial bus.

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/scan_motors.py
Pings every ID (0-252) at each baud rate and protocol until motors answer.
Butter ran the MX-28 bus at 57600 baud, protocol 1.0, on /dev/ttyAMA0.
"""
import sys
from dynamixel_sdk import PacketHandler, COMM_SUCCESS
from dxl_bus import ButterPortHandler

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyAMA0"
BAUDS = [57600, 1000000, 115200, 9600]
PROTOCOLS = [1.0, 2.0]

# Model numbers we expect (Protocol 1.0 control table, address 0).
MODELS = {29: "MX-28", 360: "MX-12W", 30: "MX-28 (2.0)", 311: "MX-64", 321: "MX-106"}

port = ButterPortHandler(PORT)   # toggles GPIO18 so the HAT passes our packets to the motors
if not port.openPort():
    sys.exit(f"Could not open {PORT}")

found_any = False
for baud in BAUDS:
    port.setBaudRate(baud)
    for proto in PROTOCOLS:
        packet = PacketHandler(proto)
        hits = []
        for dxl_id in range(253):
            model, result, error = packet.ping(port, dxl_id)
            if result == COMM_SUCCESS:
                hits.append((dxl_id, model))
        print(f"{baud:>7} baud, protocol {proto}: {len(hits)} motor(s)")
        for dxl_id, model in hits:
            print(f"    ID {dxl_id}: model {model} ({MODELS.get(model, 'unknown')})")
        found_any |= bool(hits)
    if found_any:
        break

port.release()
if not found_any:
    print("\nNo motors answered. Check motor power (MX-28 needs 12 V), the data wire,"
          "\nand that the board between the Pi and the motors is connected.")
