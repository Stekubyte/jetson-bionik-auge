#!/usr/bin/env python3
"""
Pan-Tilt-Test: beide Servos auf 90° (Mitte), dann jede Achse langsam über ihren Bereich fahren.

Grenzen am 02.12.2026 gemessen: mechanisch frei Pan 0-180°, Tilt 40-130°.
Software-Grenzen mit Sicherheitsabstand: Pan 10-170°, Tilt 45-125°.

Aufruf:   python3 pan_tilt_test.py
Abbruch:  Strg + C, sobald ein Servo brummt, streift oder am Kabel zieht.
Benötigt: pip3 install adafruit-circuitpython-servokit
"""
import time

from adafruit_servokit import ServoKit

PAN, TILT = 0, 1                     # PCA9685-Kanäle
GRENZEN = {PAN: (10, 170),
           TILT: (45, 125)}

kit = ServoKit(channels=16)
for ch in (PAN, TILT):
    # SG90: 500-2500 µs für 0-180° (Händlerdatenblatt ohne Angabe, Wert bewährt)
    kit.servo[ch].set_pulse_width_range(500, 2500)


def fahre(ch, start, ziel, schritt=1, pause=0.02):
    """Fährt in 1°-Schritten, damit Kollisionen früh auffallen."""
    s = schritt if ziel > start else -schritt
    for w in range(start, ziel + s, s):
        kit.servo[ch].angle = w
        time.sleep(pause)


try:
    # 1) Mitte: hier Hornstellung kontrollieren (Kopf schaut nach vorne, Platte senkrecht)
    kit.servo[PAN].angle = 90
    kit.servo[TILT].angle = 90
    input("Beide auf 90°. Steht die Platte mittig? Enter zum Weitermachen ...")

    # 2) Bereiche langsam abfahren
    for ch, name in ((PAN, "Pan"), (TILT, "Tilt")):
        lo, hi = GRENZEN[ch]
        print(f"{name}: 90 -> {lo} -> {hi} -> 90")
        fahre(ch, 90, lo)
        fahre(ch, lo, hi)
        fahre(ch, hi, 90)
    print("Fertig.")
finally:
    # Servos stromlos schalten (kein PWM mehr), damit nichts gegen einen Anschlag drückt
    kit.servo[PAN].angle = None
    kit.servo[TILT].angle = None
