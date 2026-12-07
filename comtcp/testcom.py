import serial

with serial.Serial("COM8", 38400, timeout=2) as a, \
     serial.Serial("COM9", 38400, timeout=2) as b:

    a.write(b"IF;")
    print("COM8 -> COM9:", b.read(3))

    b.write(b"FA;")
    print("COM9 -> COM8:", a.read(3))
