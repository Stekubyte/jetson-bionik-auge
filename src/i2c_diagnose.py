#!/usr/bin/env python3
"""
I²C-Diagnose für den PCA9685: Register Schritt für Schritt schreiben und zeigen, wo es abbricht.

Ohne Adafruit-Bibliothek (nur smbus2), damit Software-Fehler ausgeschlossen sind.
Aufruf:   python3 i2c_diagnose.py          (Kanäle 0 und 1)
          python3 i2c_diagnose.py 15       (beliebige Kanäle)
Test am besten ohne Servos und ohne Servo-Netzteil.

Befund am 02.12.2026 (erstes Board): Setup klappt, beim ersten PWM-Ausgang
"[Errno 121] Remote I/O error", danach ist der Chip weg vom Bus, auf jedem Kanal gleich.
Schluss: Ausgangsstufe defekt, Ersatzboard läuft fehlerfrei.
"""
import sys
import time

from smbus2 import SMBus

BUS, ADDR = 7, 0x40                  # Header-Pins 3/5 = Bus 7 am Orin Nano (JetPack 6)
MODE1, PRESCALE, LED0_ON_L = 0x00, 0xFE, 0x06
PULS_US = 1500                       # Mittelstellung, 50 Hz

kanaele = [int(a) for a in sys.argv[1:]] or [0, 1]


def schritt(text, funktion):
    """Einen Schritt ausführen, OK oder FEHL ausgeben. Beim ersten Fehler abbrechen."""
    try:
        ergebnis = funktion()
    except OSError as e:
        print(f"FEHL {text}: {e}")
        print("Abbruch beim ersten FEHL")
        sys.exit(1)
    zusatz = f" -> {ergebnis:#04x}" if isinstance(ergebnis, int) else ""
    print(f"OK   {text}{zusatz}")


with SMBus(BUS) as bus:
    prescale = round(25_000_000 / (4096 * 50)) - 1          # 121 bei 50 Hz
    counts = round(PULS_US * 50 * 4096 / 1e6)               # ca. 307 Zählschritte

    schritt("MODE1 lesen", lambda: bus.read_byte_data(ADDR, MODE1))
    schritt("Schlafmodus", lambda: bus.write_byte_data(ADDR, MODE1, 0x10))
    schritt("Prescale 50 Hz", lambda: bus.write_byte_data(ADDR, PRESCALE, prescale))
    schritt("Aufwachen (Auto-Increment)", lambda: bus.write_byte_data(ADDR, MODE1, 0x20))
    time.sleep(0.001)                                       # Oszillator braucht max. 500 µs
    schritt("MODE1 lesen", lambda: bus.read_byte_data(ADDR, MODE1))

    for ch in kanaele:
        basis = LED0_ON_L + 4 * ch
        werte = [0, 0, counts & 0xFF, counts >> 8]          # ON_L, ON_H, OFF_L, OFF_H
        for i, wert in enumerate(werte):
            reg = basis + i
            schritt(f"Kanal {ch}, Register {reg:#x}",
                    lambda r=reg, w=wert: bus.write_byte_data(ADDR, r, w))
        time.sleep(0.1)                                     # Ausgang schaltet jetzt
        schritt("MODE1 lesen", lambda: bus.read_byte_data(ADDR, MODE1))
        # Kanal wieder aus (Bit 4 in OFF_H = full off)
        schritt(f"Kanal {ch} aus", lambda b=basis: bus.write_byte_data(ADDR, b + 3, 0x10))

print("Alles OK")
