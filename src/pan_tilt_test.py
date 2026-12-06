#!/usr/bin/env python3
"""
Pan-Tilt-Test: beide Servos in die Mitte, dann jede Achse langsam über ihren Bereich fahren.

Pan am 02.12.2026 gemessen: mechanisch frei 0-180°, Software-Grenzen 10-170°, Mitte 90°.
Tilt am 06.12.2026 mit Kamera auf der Box gemessen: frei 80-135° (unten begrenzt die Box),
Software-Grenzen 85-130°, Mitte 110° (Kamera schaut geradeaus).

Aufruf:   python3 pan_tilt_test.py
Abbruch:  Strg + C, sobald ein Servo brummt, streift oder am Kabel zieht.
Benötigt: pip3 install adafruit-circuitpython-servokit
"""
import time

from adafruit_servokit import ServoKit

PAN, TILT = 0, 1                     # PCA9685-Kanäle
GRENZEN = {PAN: (10, 170),
           TILT: (85, 130)}
MITTE = {PAN: 90, TILT: 110}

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
    # 1) Mitte: hier kontrollieren, ob die Kamera geradeaus schaut
    kit.servo[PAN].angle = MITTE[PAN]
    kit.servo[TILT].angle = MITTE[TILT]
    input(f"Pan {MITTE[PAN]}°, Tilt {MITTE[TILT]}°. Schaut die Kamera geradeaus? Enter zum Weitermachen ...")

    # 2) Bereiche langsam abfahren
    for ch, name in ((PAN, "Pan"), (TILT, "Tilt")):
        lo, hi = GRENZEN[ch]
        m = MITTE[ch]
        print(f"{name}: {m} -> {lo} -> {hi} -> {m}")
        fahre(ch, m, lo)
        fahre(ch, lo, hi)
        fahre(ch, hi, m)
    print("Fertig.")
finally:
    # Servos stromlos schalten (kein PWM mehr), damit nichts gegen einen Anschlag drückt
    kit.servo[PAN].angle = None
    kit.servo[TILT].angle = None
