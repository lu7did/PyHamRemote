
import serial
import time

PORT_A = "COM6"
PORT_B = "COM7"

with serial.Serial(PORT_A, 38400, timeout=2) as a, \
     serial.Serial(PORT_B, 38400, timeout=2) as b:

    for state in (False, True):
        a.rts = state
        a.dtr = state
        b.rts = state
        b.dtr = state

        time.sleep(0.2)

        print(f"\nRTS/DTR = {state}")
        print(f"{PORT_A}: CTS={a.cts} DSR={a.dsr} DCD={a.cd}")
        print(f"{PORT_B}: CTS={b.cts} DSR={b.dsr} DCD={b.cd}")

    a.write(b"IF;")
    print(f"\n{PORT_A} -> {PORT_B}: {b.read(3)}")

    b.write(b"FA;")
    print(f"{PORT_B} -> {PORT_A}: {a.read(3)}")

