#!/usr/bin/env python3
"""Read-only probe for serial bus servos on the Pi's GPIO UART.

Sends PING packets only (Dynamixel Protocol 1 / Feetech SCS-STS, and Dynamixel
Protocol 2) at common baud rates and reports which IDs answer. Nothing moves.

Usage: python3 probe_servos.py [port] [max_id]
"""
import sys
import time

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/serial0"
MAX_ID = int(sys.argv[2]) if len(sys.argv) > 2 else 30
BAUDS = [1_000_000, 57_600, 115_200, 500_000, 9_600]


def p1_ping(sid):
    body = [sid, 2, 0x01]
    return bytes([0xFF, 0xFF] + body + [(~sum(body)) & 0xFF])


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x8005) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def p2_ping(sid):
    pkt = [0xFF, 0xFF, 0xFD, 0x00, sid, 3, 0, 0x01]
    c = crc16(pkt)
    return bytes(pkt + [c & 0xFF, c >> 8])


def strip_echo(buf, req):
    # On a half-duplex bus (TX tied to RX) we read our own request back first.
    return buf[len(req):] if buf.startswith(req) else buf


def find_p1_status(buf, sid):
    # Status packet: FF FF ID LEN ERR [params] CHK, LEN = params + 2
    buf = strip_echo(buf, p1_ping(sid))
    for i in range(len(buf) - 5):
        if buf[i] == 0xFF and buf[i + 1] == 0xFF and buf[i + 2] == sid:
            ln = buf[i + 3]
            if ln < 2 or i + 4 + ln > len(buf):
                continue
            body = buf[i + 2:i + 3 + ln]
            if (~sum(body)) & 0xFF == buf[i + 3 + ln]:
                return buf[i:i + 4 + ln]
    return None


def find_p2_status(buf, sid):
    buf = strip_echo(buf, p2_ping(sid))
    for i in range(len(buf) - 10):
        if buf[i:i + 4] == b"\xff\xff\xfd\x00" and buf[i + 4] == sid and buf[i + 7] == 0x55:
            return buf[i:i + 14]
    return None


def probe(ser, proto, sid):
    ser.reset_input_buffer()
    ser.write(p1_ping(sid) if proto == 1 else p2_ping(sid))
    ser.flush()
    time.sleep(0.02)
    buf = ser.read(64)
    return (find_p1_status if proto == 1 else find_p2_status)(buf, sid), buf


def main():
    found = []
    echo_seen = False
    for baud in BAUDS:
        with serial.Serial(PORT, baud, timeout=0.03) as ser:
            for proto in (1, 2):
                hits = []
                for sid in range(0, MAX_ID + 1):
                    st, raw = probe(ser, proto, sid)
                    echo_seen |= len(raw) > 0
                    if st:
                        hits.append(sid)
                        found.append((baud, proto, sid, st.hex(" ")))
                print(f"baud {baud:>8}  protocol {proto}: {hits if hits else 'none'}", flush=True)
    print()
    print("RX saw any bytes at all:", echo_seen, "(echo of our own TX means TX/RX are tied = half-duplex bus)")
    if found:
        print("FOUND servos:")
        for baud, proto, sid, st in found:
            print(f"  baud={baud} protocol={proto} id={sid} status={st}")
        # Protocol 2 model number is in the ping reply
        for baud, proto, sid, st in found:
            if proto == 2:
                b = bytes.fromhex(st.replace(" ", ""))
                print(f"  id {sid}: Dynamixel model number {b[9] | b[10] << 8}, firmware {b[11]}")
    else:
        print("No servo answered. Check servo power, wiring, or a direction-control pin.")


if __name__ == "__main__":
    main()
