#!/usr/bin/env python3
"""
Einen Servo von Hand auf Winkel stellen, um Mitte und Anschläge zu finden.

Aufruf:   python3 servo_einzeln.py 0      (Kanal 0 = Pan)
          python3 servo_einzeln.py 1      (Kanal 1 = Tilt)
Bedienung: Winkel 0-180 eingeben und Enter. q beendet, der Servo wird dann stromlos.
Vorgehen: bei 90 starten, dann in 5°-Schritten nach unten und oben, bis die Mechanik anliegt
          oder der Servo brummt. Diese Werte minus Sicherheitsabstand sind die Software-Grenzen.
Benötigt: pip3 install adafruit-circuitpython-servokit
"""
import sys

from adafruit_servokit import ServoKit

kanal = int(sys.argv[1]) if len(sys.argv) > 1 else 1
name = {0: "Pan", 1: "Tilt"}.get(kanal, f"Kanal {kanal}")
# Kalibrierte Software-Grenzen (02.12.2026). Werte außerhalb werden gefahren, aber mit Warnung,
# damit sich neue Grenzen weiterhin suchen lassen.
GRENZEN = {0: (10, 170), 1: (45, 125)}

kit = ServoKit(channels=16)
kit.servo[kanal].set_pulse_width_range(500, 2500)   # wie in pan_tilt_test.py

try:
    while True:
        eingabe = input(f"{name}-Winkel 0-180 (q = Ende): ").strip().lower()
        if eingabe == "q":
            break
        try:
            winkel = float(eingabe)
        except ValueError:
            print("Bitte eine Zahl oder q eingeben.")
            continue
        if not 0 <= winkel <= 180:
            print("Nur 0 bis 180°.")
            continue
        lo, hi = GRENZEN.get(kanal, (0, 180))
        if not lo <= winkel <= hi:
            print(f"Achtung: außerhalb der Grenzen {lo}-{hi}°. Bei Brummen sofort zurück auf 90.")
        kit.servo[kanal].angle = winkel
finally:
    kit.servo[kanal].angle = None   # stromlos, damit der Servo nicht gegen einen Anschlag drückt
