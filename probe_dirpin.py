#!/usr/bin/env python3
"""Find the half-duplex direction pin of the Dynamixel adapter HAT. PING only - nothing moves.

For each free GPIO and both polarities: drive the pin to "TX", send a ping,
switch it to "RX", listen. Reports any pin/polarity/baud/protocol/ID that answers.
All tested pins are returned to plain inputs afterwards.
"""
import time

import lgpio
import serial

from probe_servos import find_p1_status, find_p2_status, p1_ping, p2_ping

PORT = "/dev/serial0"
PINS = [4, 5, 6, 12, 13, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]
BAUDS = [57_600, 1_000_000]
IDS = range(0, 8)


def try_combo(h, ser, pin, tx_level, proto, sid):
    req = p1_ping(sid) if proto == 1 else p2_ping(sid)
    ser.reset_input_buffer()
    lgpio.gpio_write(h, pin, tx_level)
    ser.write(req)
    ser.flush()                       # wait until bytes have left the UART
    lgpio.gpio_write(h, pin, 1 - tx_level)
    time.sleep(0.01)
    buf = ser.read(64)
    st = (find_p1_status if proto == 1 else find_p2_status)(buf, sid)
    return st, buf


def main():
    h = lgpio.gpiochip_open(0)
    found = []
    try:
        for baud in BAUDS:
            with serial.Serial(PORT, baud, timeout=0.02) as ser:
                for pin in PINS:
                    for tx_level in (1, 0):
                        lgpio.gpio_claim_output(h, pin, 1 - tx_level)
                        any_bytes = False
                        hits = []
                        for proto in (1, 2):
                            for sid in IDS:
                                st, raw = try_combo(h, ser, pin, tx_level, proto, sid)
                                any_bytes |= bool(raw)
                                if st:
                                    hits.append((proto, sid))
                                    found.append((baud, pin, tx_level, proto, sid, st.hex(" ")))
                        lgpio.gpio_free(h, pin)
                        lgpio.gpio_claim_input(h, pin)
                        lgpio.gpio_free(h, pin)
                        flag = f"HITS {hits}" if hits else ("bytes seen" if any_bytes else "-")
                        print(f"baud {baud:>7} GPIO{pin:<2} TX={'high' if tx_level else 'low '}: {flag}", flush=True)
                        if hits:
                            break
    finally:
        lgpio.gpiochip_close(h)
    print()
    if found:
        print("FOUND:")
        for baud, pin, tx, proto, sid, st in found:
            print(f"  baud={baud} dir_pin=GPIO{pin} tx_level={tx} protocol={proto} id={sid} status={st}")
    else:
        print("Nothing answered on any pin. Servo power may be off.")


if __name__ == "__main__":
    main()
