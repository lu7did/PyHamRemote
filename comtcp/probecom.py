
import serial
from serial.tools import list_ports

for port in sorted(list_ports.comports()):
    print(f"{port.device:6} {port.description}")

    try:
        with serial.Serial(port.device, 38400, timeout=1):
            print("       OK - Disponible")
    except Exception as e:
        print(f"       ERROR - {e}")

