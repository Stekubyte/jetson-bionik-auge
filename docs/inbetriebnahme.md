# Inbetriebnahme Pan-Tilt-Einheit (02.12.2026)

Dieses Protokoll beschreibt, wie die Servoansteuerung in Betrieb genommen wurde: I²C-Bus finden, ein defektes Board eingrenzen und den Bewegungsbereich kalibrieren.

![Pan-Tilt-Einheit vor der Kameramontage](../media/pantilt_ohne_kamera.webp)

*Pan-Tilt-Einheit nach der Kalibrierung, noch ohne Kamera. Unten der Fuß mit Kreuzhorn, darüber der Pan-Servo in der Tapa, rechts die Kameraplatte mit Tilt-Servo und Gelenkgabel für die C270.*

## 1. I²C-Bus finden

Auf Bus 1 zeigte `i2cdetect` nur `UU` bei 0x25 und 0x40. `UU` heißt, dass ein Treiber des Jetson die Adresse belegt. Das waren also Bauteile auf der Jetson-Platine, nicht der PCA9685.

Unter JetPack 6 liegen die Header-Pins 3 und 5 auf **Bus 7**:

```bash
sudo i2cdetect -y -r 7
```

| Adresse | Bedeutung |
|---|---|
| `40` | PCA9685 |
| `70` | All-Call-Adresse des PCA9685. Sie verschwindet, sobald ein Skript den Chip initialisiert. Das ist normal. |

## 2. Fehlersuche: defektes erstes Board

**Symptom:** Die Initialisierung lief durch. Beim ersten PWM-Ausgang kam `[Errno 121] Remote I/O error`, danach war der Chip nicht mehr am Bus.

Mit [`src/i2c_diagnose.py`](../src/i2c_diagnose.py) wurden die Register einzeln geschrieben, um die Abbruchstelle zu finden:

```
OK   MODE1 lesen -> 0x11
OK   Schlafmodus
OK   Prescale 50 Hz
OK   Aufwachen (Auto-Increment)
OK   MODE1 lesen -> 0x20
OK   Kanal 15, Register 0x42
...
FEHL MODE1 lesen: [Errno 121] Remote I/O error
```

| Geprüft | Ergebnis |
|---|---|
| Ohne Servos und ohne Servo-Netzteil | Fehler bleibt |
| Kanal 0 und Kanal 15 | gleiches Verhalten, also kein einzelner Kanal |
| Neue Jumperkabel, anderer GND-Pin | Fehler bleibt |
| POWER-LED | leuchtet hell, VCC ist da |
| Skript ohne Adafruit-Bibliothek (nur smbus2) | Fehler bleibt, also keine Software-Ursache |

**Schluss:** Die Ausgangsstufe des ersten Boards war defekt. Das Ersatzboard läuft fehlerfrei.

**Reset eines hängenden Boards:** alle 4 Kabel am PCA9685 abziehen, 10 s warten, GND zuerst wieder anstecken. Nur VCC abziehen reicht nicht, weil sich der Chip über SDA und SCL mitversorgt.

## 3. Kalibrierung des Bewegungsbereichs

Jede Achse wurde mit [`src/servo_einzeln.py`](../src/servo_einzeln.py) in 5°-Schritten abgefahren, bis die Mechanik anlag oder der Servo brummte.

| Achse | Kanal | mechanisch frei | Software-Grenzen | Mitte |
|---|---|---|---|---|
| Pan | 0 | 0° bis 180° | 10° bis 170° | 90°, Kopf schaut nach vorne |
| Tilt | 1 | 40° bis 130° | 45° bis 125° | 90°, Kameraplatte senkrecht |

> **Update 06.12.2026:** Mit montierter Kamera schaut das Auge erst bei Tilt 110° geradeaus. Tilt ist jetzt frei von 80° bis 135° (unten begrenzt die Box), die Software-Grenzen sind 85° bis 130°, die Mitte 110°. Details: [tracking.md](tracking.md#4-ausgangslage-tilt-am-anschlag-sakkaden-ketten)

Pulsbereich: 500 bis 2500 µs für 0 bis 180°. Die Grenzen sind in [`src/pan_tilt_test.py`](../src/pan_tilt_test.py) und [`src/bionisches_auge.py`](../src/bionisches_auge.py) eingetragen.

**Zwischenfall beim ersten Volltest:** Die Tilt-Platte stieß an, der Servo blockierte und lief erst nach einer Pause wieder. Dabei ist das Horn auf der Welle verrutscht. Die Platte stand danach erst bei 45° senkrecht statt bei 90°. Ein Zahn am Horn entspricht etwa 17°, so viel lässt sich in der Software nicht sinnvoll ausgleichen. Deshalb wurde das Horn bei 90° neu aufgesetzt und fest verschraubt. Danach war der Bereich symmetrisch um 90°.

**Ergebnis:** Der Volltest mit beiden Achsen über den ganzen Bereich lief ohne Brummen, Streifen oder Kabelzug.

## 4. Lehren

- Neue Mechanik immer zuerst mit dem Einzel-Skript in 5°-Schritten abfahren, erst dann den Volltest starten.
- Nach einer Blockade Mitte und Hornsitz neu prüfen.
- Bei I²C-Fehlern die Register einzeln schreiben. So zeigt sich, ob Kommunikation, Konfiguration oder Ausgang das Problem ist.
- Vor dem Abbauen die Verkabelung fotografieren.

## Nächste Schritte

- Plataforma auf eine Grundplatte schrauben, damit der Fuß bei schnellen Pan-Bewegungen nicht mitdreht.
- C270 in die Gelenkgabel montieren. Vorher prüfen, ob die Kamera an dieser Kante nach vorne schaut.
- Kamerabild testen, dann den Regelkreis schließen.
