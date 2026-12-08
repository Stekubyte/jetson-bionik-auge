# Bionisches Kameraauge mit NVIDIA Jetson

Eine Pan-Tilt-Kamera folgt einem farbigen Ball. Sie bewegt sich dabei nach dem Vorbild des menschlichen Auges: ruhige Folgebewegung bei kleinen Abweichungen, schnelle Sakkade bei großen Sprüngen und Fixation, wenn das Ziel in der Mitte liegt.

*English: A bio-inspired pan-tilt camera eye on an NVIDIA Jetson Orin Nano. It tracks a colored ball using smooth pursuit, saccades and fixation, modeled on human eye movements.*

![Fertiger Aufbau: Logitech C270 im 3D-gedruckten Pan-Tilt-Halter mit zwei SG90-Servos](media/aufbau.webp)

> Demo-Video folgt.

## Projektstand

| Baustein | Stand |
|---|---|
| Jetson eingerichtet (JetPack 6.2, L4T 36.5), I²C-Bus 7 | erledigt |
| Webcam (Logitech C270) und Livebild mit OpenCV | erledigt |
| Ballerkennung per HSV-Farbschwelle, Werte gemessen | erledigt |
| Pan-Tilt-Halter V2 und Servohörner in Fusion angepasst, Druckdateien | erledigt |
| Pan-Tilt-Einheit gedruckt und montiert | erledigt |
| Servoansteuerung über PCA9685 (I²C), Fehlersuche und Kalibrierung | erledigt (02.12.2026) |
| Kamera auf den Halter montiert, Bildrate auf 30 fps gebracht | erledigt (03.12.2026) |
| Regelkreis geschlossen: Kamera folgt dem Ball, Verstärkung gegen Zucken abgestimmt | erledigt (03.12.2026) |
| Prädiktiver Regler (Totzeit herausgerechnet, Geschwindigkeit geschätzt), 9 Messungen | erledigt (06.12.2026) |
| Tilt-Servo blockiert zeitweise | Ursache vermutlich behoben, wird beobachtet |
| Bildwinkel und Totzeit genau messen, Vergleich mit gleicher Bewegung (Pendel) | geplant |
| Version 2: Objekterkennung mit YOLO/TensorRT statt Farbball | geplant |

## Bionischer Ansatz

Das Projekt folgt dem Vorgehen der Bionik nach VDI 6220: Vorbild verstehen, Prinzip abstrahieren, technisch umsetzen, mit dem Vorbild vergleichen.

| Menschliches Auge | Umsetzung im Projekt |
|---|---|
| Augenmuskeln für horizontale und vertikale Blickbewegung | Pan-Servo (Kanal 0) und Tilt-Servo (Kanal 1) |
| Fixation: kleine Abweichungen werden toleriert | Totzone von 1° ohne Korrektur |
| Folgebewegung (smooth pursuit) mit Vorhersage der Zielgeschwindigkeit | Alpha-Beta-Filter schätzt die Ballgeschwindigkeit, der Regler steuert sie vor |
| Sakkade: schneller Sprung zum neuen Ziel | Sprung ab 8° Fehler, dorthin, wo der Ball nach dem Sprung sein wird |
| Sakkadische Suppression: Wahrnehmung während der Sakkade gedämpft | Kamerabilder werden kurz ignoriert, bis der Servo angekommen ist |
| Mikrosakkaden korrigieren Abdriften während der Fixation | kleiner Sprung, wenn ein Restfehler über 1° länger als 0,3 s bleibt |

Bionisch ist hier also nicht das Aussehen, sondern die Blicksteuerung. Als nächster Schritt sollen Latenz und Folgeverhalten gemessen und mit Werten vom Menschen aus der Literatur verglichen werden.

## Regelung

Die Kamera sitzt auf den Servos und bewegt sich mit. Der Blickfehler im Bild ist deshalb direkt der Regelfehler. Pro Kamerabild (Abtastzeit ca. 33 ms bei 30 fps) wird der Sollwinkel nachgeführt:

$$u_k = u_{k-1} + g \cdot e_k$$

Dabei ist $u_k$ der Sollwinkel des Servos, $e_k$ der Blickfehler in Grad und $g$ die Verstärkung. Das entspricht einem diskreten I-Regler. Mit einer Totzeit von $d$ Abtastschritten gilt die charakteristische Gleichung

$$z^{d+1} - z^{d} + g = 0$$

Daraus folgen die Stabilitätsgrenzen:

| Totzeit $d$ (Bilder à 33 ms) | stabil für $g <$ |
|---|---|
| 2 | 0,618 |
| 3 | 0,445 |
| 4 | 0,347 |

Bei den ersten Tests zuckte das Auge, weil der Bildwinkel zu groß angenommen war und die Totzeit länger ist als gedacht. Im Skript ist deshalb jetzt $g = 0{,}25$ eingestellt. Damit bleibt der Kreis auch bei 4 Bildern Totzeit stabil. Details: [docs/tracking.md](docs/tracking.md)

Den Pixelfehler rechnet das Skript über das Lochkameramodell in einen Winkel um:

$$\theta = \arctan\left(\frac{x - c_x}{f_x}\right)$$

Dabei ist $x$ die Ballposition in Pixeln, $c_x$ die Bildmitte und $f_x$ die Brennweite in Pixeln.

### Prädiktiver Regler

Der I-Regler läuft wegen der Totzeit von etwa 100 bis 120 ms immer hinter einem bewegten Ball her, und seine Sakkaden landen hinter dem Ball. Der prädiktive Regler rechnet die Totzeit nach dem Prinzip des Smith-Prädiktors heraus. Das Skript merkt sich, welchen Servowinkel es wann befohlen hat, und bestimmt so den Zielwinkel zu dem Zeitpunkt, den das Bild zeigt:

$$\theta_\mathrm{mess} = u(t - L) + R \cdot e$$

Ein Alpha-Beta-Filter je Achse schätzt daraus Zielwinkel $\hat\theta$ und Zielgeschwindigkeit $\hat v$. Die Folgebewegung regelt dann auf den vorhergesagten Fehler $e_p = \hat\theta + \hat v L - u$ und steuert die Geschwindigkeit vor:

$$u_k = u_{k-1} + G_\mathrm{präd} \cdot e_p + K \, \hat v \, \Delta t$$

Bis dieser Regler stabil lief, brauchte es fünf Stufen. Unter anderem fuhr Tilt nach einer Lücke vom Ball weg (falsches $\Delta t$ im Filter), und Pan pendelte mit 3,5 Hz (Filter zu scharf). Die Fehlersuche mit Messungen und Simulation steht in [docs/tracking.md](docs/tracking.md).

![Messung 9: Blickfehler und Servowinkel mit dem prädiktiven Regler](media/messung_9.webp)

**Ergebnis (Messung 9 gegen alten Regler):** Gleich ruhig, wenn der Ball stillsteht, und etwa 28 % kleinerer Fehler bei schneller Bewegung.

| Ballgeschwindigkeit | mittlerer Pan-Fehler alt | prädiktiv |
|---|---|---|
| 0–5 °/s | 0,86° | 0,87° |
| 15–30 °/s | 3,15° | 2,28° |
| 30–60 °/s | 4,58° | 3,31° |

Der Ball wurde in jedem Lauf von Hand bewegt, der Vergleich ist deshalb grob. Der alte Regler läuft weiter mit `--alt`.

## Hardware

- NVIDIA Jetson Orin Nano Developer Kit mit 256-GB-NVMe-SSD
- Logitech C270 (USB, 720p)
- 2× SG90 mit Metallgetriebe
- PCA9685 (16-Kanal-PWM-Treiber, I²C-Adresse 0x40)
- Eigenes 5-V-Netzteil für die Servos
- 3D-gedruckter Pan-Tilt-Halter V2 mit Gelenkgabel für die C270

![Druckteile des Pan-Tilt-Halters V2 und der Servohörner in Fusion](media/fusion_ansicht.png)

Stückliste mit Preisen: [docs/stueckliste.md](docs/stueckliste.md) · Verkabelung: [docs/verkabelung.md](docs/verkabelung.md)

## Inbetriebnahme

Die Servoansteuerung lief nicht auf Anhieb. Das erste PCA9685-Board brach beim ersten PWM-Ausgang mit `Remote I/O error` ab. Mit einem eigenen Diagnoseskript, das die Register einzeln schreibt, ließ sich der Fehler Schritt für Schritt eingrenzen: Verkabelung, Kanal, Versorgung und Software schieden aus, die Ausgangsstufe des Boards war defekt. Mit dem Ersatzboard wurde danach der Bewegungsbereich jeder Achse gemessen.

| Achse | mechanisch frei | Software-Grenzen |
|---|---|---|
| Pan | 0° bis 180° | 10° bis 170° |
| Tilt | 80° bis 135° (mit Kamera) | 85° bis 130°, Mitte 110° |

Ausführliches Protokoll: [docs/inbetriebnahme.md](docs/inbetriebnahme.md)

## Erste Tracking-Tests

Beim ersten geschlossenen Regelkreis traten drei Probleme auf, die jetzt gelöst sind:

| Problem | Ursache | Lösung |
|---|---|---|
| nur 19 statt 30 fps | ein einziger Treiberpuffer verwirft Bilder | 2 Puffer, Bildrate fest auf 30 fps |
| Tilt lief vom Ball weg | Vorzeichen der Tilt-Achse falsch herum | `RICHTUNG_TILT = -1` |
| Auge zuckte | Bildwinkel 60° statt ca. 45° angenommen, wirksame Verstärkung über der Stabilitätsgrenze | `HFOV_GRAD = 45`, `G_FOLGE = 0,25` |

Danach folgte der prädiktive Regler (siehe [Regelung](#prädiktiver-regler)). Protokoll mit Messwerten und Rechnung: [docs/tracking.md](docs/tracking.md)

## Schnellstart (auf dem Jetson)

OpenCV ist unter JetPack 6 vorinstalliert. Die übrigen Pakete:

```bash
pip3 install --user -r requirements.txt
cd src
sudo i2cdetect -y -r 7                # PCA9685 muss als 40 erscheinen
python3 i2c_diagnose.py               # nur bei I²C-Fehlern: Register einzeln prüfen
python3 servo_einzeln.py 1            # eine Achse von Hand stellen (0 = Pan, 1 = Tilt)
python3 pan_tilt_test.py              # beide Achsen über den ganzen Bereich fahren
python3 kamera_test.py                # Kamera prüfen (Auflösung, Format, fps)
python3 kamera_tempo.py               # nur bei zu wenig fps: Puffer und Fenster vergleichen
python3 bionisches_auge.py --hsv      # Farbschwelle für den Ball einstellen
python3 bionisches_auge.py            # Tracking mit prädiktivem Regler, schreibt messung.csv
python3 bionisches_auge.py --alt      # Tracking mit dem alten I-Regler (Vergleich)
python3 plot_messung.py               # Messung auswerten, speichert messung.png
```

## Ordnerstruktur

| Ordner | Inhalt |
|---|---|
| `src/` | Python-Skripte: Hauptprogramm, Servo- und I²C-Tests, Kamera- und Tempotest, HSV-Übung am Foto, Auswertung |
| `cad/pan-tilt-c270-v2/` | Fusion-Archiv, STL, 3MF-Druckplatten, Montageanleitung, Erzeugungsskripte |
| `docs/` | Stückliste, Verkabelung, Inbetriebnahme, Tracking-Tests, Projektablauf, Jetson-Datenblatt |
| `media/` | Bilder und Messplots |
| `data/messungen/` | Rohdaten der Tracking-Messungen (CSV) |

## Quellen und Lizenzen

- **Code** (`src/`): MIT-Lizenz, siehe [LICENSE](LICENSE).
- **Pan-Tilt-Halter**: Remix von fbuenonet, „Mini Pan Tilt - Servo G9“, Thingiverse thing:708819 (CC BY-SA). Die Anpassung steht unter derselben Lizenz, siehe [cad/pan-tilt-c270-v2/LICENSE.md](cad/pan-tilt-c270-v2/LICENSE.md).
- **C270-Gelenkmaße**: adamoell, „Logitech C270 Tripod Mount“, Thingiverse thing:4233794 (CC BY).
- **Servohorn-Verzahnung**: mezger, [customizable-servo-arm](https://github.com/mezger/customizable-servo-arm) (LGPL-2.1, Lizenztext im Ordner `cad/pan-tilt-c270-v2/Quellen/customizable-servo-arm/`).
