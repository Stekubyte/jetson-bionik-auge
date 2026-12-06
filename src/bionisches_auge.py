#!/usr/bin/env python3
"""
Bionisches Auge, Stufe 1: Eine Pan-Tilt-Kamera folgt einem farbigen Ball.

Hardware
  Jetson Orin Nano Dev Kit, USB-Webcam, 2x SG90, PCA9685 an I2C-Bus 7 (Header-Pins 3 und 5).

Bionik: zwei Betriebsarten wie beim menschlichen Auge
  Folgebewegung (smooth pursuit): kleiner Fehler -> I-Regler mit Gain G_FOLGE.
  Sakkade: großer Fehler -> Sprung direkt aufs Ziel. Danach werden Bilder kurz
           ignoriert (sakkadische Suppression), bis der Servo angekommen ist.
  Fixation: Fehler in der Totzone -> keine Bewegung.

Aufruf
  python3 bionisches_auge.py --test     Servos testen (zuerst ohne Kamera auf dem Halter!)
  python3 bionisches_auge.py --hsv      Farbschwelle für den Ball mit Schiebereglern einstellen
  python3 bionisches_auge.py            Tracking starten, Messdaten landen in messung.csv
  python3 bionisches_auge.py --alt      Tracking mit dem alten Regler ohne Vorhersage (Vergleich)
  Beenden mit q im Bildfenster oder Strg+C.

Stand 03.12.2026: Regelkreis auf der Hardware geschlossen. Pan folgt dem Ball, Tilt nach
Vorzeichenwechsel ebenfalls. Gegen Zucken HFOV auf 45° und G_FOLGE auf 0,25 gesenkt.
Stand 06.12.2026: Messung 3 zeigte Tilt fast dauernd am Anschlag 125° (Ball zu hoch, Kamera
schaut erst bei Tilt 110° geradeaus). Der dauerhafte Tilt-Fehler löste Sakkaden aus, Pan zuckte.
Neu: Tilt-Grenzen 85-130° und Mitte 110° (mit Kamera auf der Box gemessen), Anti-Windup für die
Sakkadenentscheidung, Logging jedes Bildes mit Ballposition, beim Beenden langsam zur Mitte.
Messung 4 (06.12.2026): Totzeit ca. 3 Bilder (ca. 120 ms), Ball bis ca. 50 °/s (p95), Folgefehler
wächst mit der Ballgeschwindigkeit, Sakkaden landen hinter dem Ball (Treppen).
Neu: prädiktiver Regler (Alpha-Beta-Filter für Zielwinkel und -geschwindigkeit, Totzeit über den
Servoverlauf herausgerechnet, Vorsteuerung, vorausschauende Sakkade). In der Simulation mit
gemessener Totzeit sinkt der wahre RMS-Fehler von ca. 5,4° auf ca. 2,7°.
Messung 5 (06.12.2026): Pan glatt, aber Tilt fuhr dreimal vom Ball weg. Ursache: Nach der Suppression
wurde das Residuum durch ein Bild statt durch die ganze Lücke geteilt (v bis -99 °/s), danach steuerte
die falsche Geschwindigkeit vor. Korrigiert: dt seit letzter Messung, keine Messung am Bildrand,
v erst nach 4 Messungen und nur zu 80 % genutzt, v wird abgebaut, wenn das Auge dem Ziel voraus ist,
Sakkade ohne Vorhalt bei falscher Richtung, bei kurzem Verlust Blick zur letzten Schätzung.
Latenz bei 30 fps: 3 Bilder ≈ 0,10 s.
Messung 6 (06.12.2026): Tilt läuft nicht mehr weg. Fehler bei 15-60 °/s ca. 40 % kleiner als mit dem
alten Regler, aber in Ruhe unruhiger (v-Rauschen ca. 4 °/s). Neu: Vorsteuerung erst ab 6 °/s,
Fixation mit Hysterese (halten bis 2° Fehler), Mikrosakkade bei Restfehler > 1° länger als 0,3 s.
Messung 7 (06.12.2026): Pan pendelte mit ca. 3,5 Hz und ±2° (Grenzzyklus). Bildfehler folgt dem
Pan-Befehl nach 3-4 Bildern, Modell nahm 3 an. In der Simulation mit 0,11 s Bildalter, Servospiel und
Rauschen reproduziert. Robuster: LATENZ_S 0,115, G_PRAED 0,3, FILTER_BETA 0,07. Fixation mit
Hysterese auch, wenn eine Achse am Anschlag steht.
"""

import argparse
import csv
import math
import subprocess
import time
from collections import deque

import cv2
import numpy as np
from smbus2 import SMBus

# ---------------- Einstellungen ----------------
I2C_BUS = 7            # Pins 3/5 am Orin Nano Dev Kit. Prüfen: sudo i2cdetect -y -r 7
PCA_ADDR = 0x40        # Standardadresse des PCA9685
KANAL_PAN, KANAL_TILT = 0, 1

PULS_MIN_US, PULS_MAX_US = 500, 2500   # 0..180°, wie bei der Kalibrierung mit pan_tilt_test.py
# Software-Grenzen. Pan am 02.12.2026 gemessen (mechanisch frei 0-180°).
# Tilt am 06.12.2026 mit Kamera auf der Box gemessen: frei 80-135° (unten begrenzt die Box).
GRENZEN_PAN = (10.0, 170.0)            # 10° Abstand schützt Endanschläge und Kabel
GRENZEN_TILT = (85.0, 130.0)           # 5° Abstand zum mechanischen Anschlag
# Mitte = Kamera schaut geradeaus. Tilt 110°, weil die Kamera an der Gabel nach unten geneigt sitzt.
MITTE_PAN, MITTE_TILT = 90.0, 110.0
RICHTUNG_PAN, RICHTUNG_TILT = -1, -1   # Vorzeichen je nach Einbau, am 03.12.2026 geprüft (Tilt lief mit +1 vom Ball weg)
                                       # Tilt: größerer Winkel = Kamera schaut nach oben (06.12.2026)

KAMERA = 0                 # /dev/video0
BREITE, HOEHE = 640, 480
HFOV_GRAD = 45.0           # C270: ca. 55° diagonal laut Logitech -> ca. 45° horizontal bei 4:3 (Annahme, noch messen)

HSV_UNTEN = (22, 105, 124)  # gemessen am 21.11.2026 mit --hsv (gelber Ball)
HSV_OBEN = (48, 255, 255)
MIN_FLAECHE_PX = 300       # kleinere Flecken gelten als Rauschen

G_FOLGE = 0.25             # I-Gain Folgebewegung. Stabil für g < 0,618 / 0,445 / 0,347 bei 2 / 3 / 4 Bildern Totzeit
TOTZONE_GRAD = 1.0         # Fixation: darunter keine Korrektur (PWM-Auflösung ca. 0,5°)
SAKKADE_AB_GRAD = 8.0      # ab diesem Fehler springt das Auge
SUPPRESSION_S = 0.25       # so lange nach einer Sakkade keine Bilder auswerten

# Vorhersage (prädiktive Folgebewegung und Sakkade, wie beim Menschen). False = alter Regler.
PRAEDIKTION = True
LATENZ_S = 0.115           # Servobefehl bis Wirkung im Bild. Messung 7: Bildfehler folgt dem Pan-Befehl nach 3-4 Bildern (30 fps)
G_PRAED = 0.3              # Gain auf den vorhergesagten Fehler (Totzeit ist herausgerechnet)
FILTER_ALPHA, FILTER_BETA = 0.5, 0.07   # Alpha-Beta-Filter. Beta klein: v ruhiger, robust gegen Latenzfehler (Messung 7)
V_MAX = 120.0              # °/s, größere Schätzwerte gelten als Ausreißer
V_FIXATION = 6.0           # °/s, darunter gilt das Ziel als ruhig: keine Vorsteuerung, Fixation möglich
FIXATION_HALTEN_GRAD = 2.0 # Hysterese: Fixation erst verlassen, wenn der Fehler größer wird (wie Mikrosakkaden-Toleranz)
FIXATION_HALTEN_V = 10.0   # °/s, oder wenn das Ziel deutlich schneller wird
MIKROSAKKADE_S = 0.3       # bleibt in der Fixation ein Restfehler > TOTZONE so lange, korrigiert ein kleiner Sprung
SAKKADE_FLUG_S = 0.08      # geschätzte Dauer des Servosprungs, Sakkade zielt so weit voraus
VERLOREN_RESET_S = 0.3     # so lange ohne Ball, dann Schätzung verwerfen
K_VORSTEUERUNG = 0.8       # Anteil der geschätzten Geschwindigkeit, der vorgesteuert wird (Reserve gegen Schätzfehler)
MIN_MESSUNGEN = 4          # so viele Messungen nach dem Wiederfinden, bevor v genutzt wird
RAND_PX = 25               # Ball näher am Bildrand: Schwerpunkt verfälscht, keine Messung für den Filter


# ---------------- PCA9685 direkt über smbus2 ----------------
class PCA9685:
    """Minimaltreiber. Umgeht Adafruit Blinka, das auf dem Orin Nano oft das Board nicht erkennt."""
    MODE1, PRESCALE, LED0_ON_L = 0x00, 0xFE, 0x06

    def __init__(self, bus_nr, addr=0x40, freq_hz=50):
        self.bus = SMBus(bus_nr)
        self.addr = addr
        self.freq = freq_hz
        # Prescaler = round(f_osc / (4096 * f_pwm)) - 1, f_osc = 25 MHz -> 121 bei 50 Hz
        prescale = round(25_000_000 / (4096 * freq_hz)) - 1
        self.bus.write_byte_data(addr, self.MODE1, 0x10)      # Sleep (nur dann darf der Prescaler gesetzt werden)
        self.bus.write_byte_data(addr, self.PRESCALE, prescale)
        self.bus.write_byte_data(addr, self.MODE1, 0x00)      # aufwecken
        time.sleep(0.001)                                     # Oszillator braucht max. 500 µs
        self.bus.write_byte_data(addr, self.MODE1, 0x20)      # Auto-Increment für Blockschreiben

    def puls_us(self, kanal, us):
        # 1 Zählschritt = 1 / (f_pwm * 4096) ≈ 4,88 µs bei 50 Hz
        counts = int(round(us * self.freq * 4096 / 1e6))
        counts = max(0, min(4095, counts))
        self.bus.write_i2c_block_data(self.addr, self.LED0_ON_L + 4 * kanal,
                                      [0, 0, counts & 0xFF, counts >> 8])

    def aus(self, kanal):
        # Bit 4 in LEDn_OFF_H = "full off": Servo wird kraftlos statt Position zu halten
        self.bus.write_i2c_block_data(self.addr, self.LED0_ON_L + 4 * kanal, [0, 0, 0, 0x10])

    def close(self):
        self.bus.close()


class Servo:
    def __init__(self, pca, kanal, grenzen, start_grad=90.0):
        self.pca, self.kanal = pca, kanal
        self.w_min, self.w_max = grenzen
        self.winkel = start_grad
        self.verlauf = deque(maxlen=60)   # (Zeit, Befehl), für den Winkel vor der Latenz
        self.setze(start_grad)

    def setze(self, winkel_grad):
        self.winkel = min(max(winkel_grad, self.w_min), self.w_max)
        us = PULS_MIN_US + (PULS_MAX_US - PULS_MIN_US) * self.winkel / 180.0
        self.pca.puls_us(self.kanal, us)
        self.verlauf.append((time.monotonic(), self.winkel))

    def winkel_um(self, t_abs):
        """Befehlswinkel zum Zeitpunkt t_abs (time.monotonic). Dazu passt das Kamerabild nach der Latenz."""
        w = self.verlauf[0][1]
        for t, wi in self.verlauf:
            if t > t_abs:
                break
            w = wi
        return w

    def am_anschlag(self, schritt):
        """True, wenn der Servo an der Grenze steht und der Schritt weiter hinaus zeigt."""
        return (schritt > 0 and self.winkel >= self.w_max - 0.1) or \
               (schritt < 0 and self.winkel <= self.w_min + 0.1)

    def fahre_langsam(self, ziel, grad_pro_schritt=1.0, pause_s=0.02):
        """In kleinen Schritten zum Ziel, z. B. beim Beenden zurück zur Mitte."""
        while abs(ziel - self.winkel) > grad_pro_schritt:
            self.setze(self.winkel + math.copysign(grad_pro_schritt, ziel - self.winkel))
            time.sleep(pause_s)
        self.setze(ziel)


class Zielschaetzer:
    """Alpha-Beta-Filter für eine Achse: schätzt Zielwinkel theta (in Servograd) und Geschwindigkeit v.

    Messung: theta = u(t - Latenz) + R * e. u ist der Servobefehl zu dem Zeitpunkt, den das Bild zeigt,
    e der Blickfehler im Bild, R das Vorzeichen der Achse.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self.theta, self.v, self.t = None, 0.0, None
        self.t_mess, self.n = None, 0

    def messen(self, t, theta_mess):
        if self.theta is None:
            self.theta, self.v, self.t, self.t_mess, self.n = theta_mess, 0.0, t, t, 1
            return
        # Zeit seit der letzten echten Messung, nicht seit der letzten Vorhersage. Sonst wird das
        # Residuum nach einer Suppression (ca. 0,25 s) durch ein einziges Bild (33 ms) geteilt,
        # und v springt auf unsinnige Werte (Messung 5: -99 °/s, Tilt fuhr vom Ball weg).
        dt = max(t - self.t_mess, 1e-3)
        self.vorhersagen(t)
        r = theta_mess - self.theta                       # Residuum
        self.theta += FILTER_ALPHA * r
        self.v = max(-V_MAX, min(V_MAX, self.v + FILTER_BETA * r / dt))
        self.t_mess, self.n = t, self.n + 1

    @property
    def v_nutzbar(self):
        """Geschwindigkeit für Vorsteuerung und Sakkaden-Vorhalt: erst nach einigen Messungen und
        erst ab V_FIXATION. Darunter ist die Schätzung vor allem Rauschen (Messung 6: |v| in Ruhe
        im Median 4 °/s), und die Vorsteuerung würde das Auge unruhig machen."""
        if self.n < MIN_MESSUNGEN or abs(self.v) < V_FIXATION:
            return 0.0
        return K_VORSTEUERUNG * self.v

    def vorhersagen(self, t):
        """Schätzung ohne Messung bis t weiterschieben (z. B. während der Suppression)."""
        if self.theta is not None:
            self.theta += self.v_nutzbar * (t - self.t)
            self.t = t

    def winkel_in(self, s):
        return self.theta + self.v_nutzbar * s


# ---------------- Bildverarbeitung ----------------
def finde_ziel(bild, unten, oben):
    """Liefert (x, y, Fläche in px) des größten Flecks in der Farbschwelle oder None."""
    hsv = cv2.cvtColor(bild, cv2.COLOR_BGR2HSV)
    maske = cv2.inRange(hsv, np.array(unten, np.uint8), np.array(oben, np.uint8))
    maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))  # Rauschen entfernen
    konturen, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not konturen:
        return None, maske
    k = max(konturen, key=cv2.contourArea)
    if cv2.contourArea(k) < MIN_FLAECHE_PX:
        return None, maske
    m = cv2.moments(k)
    return (m["m10"] / m["m00"], m["m01"] / m["m00"], cv2.contourArea(k)), maske


def pixel_zu_grad(dx_px, f_px):
    """theta = arctan(dx / f): Winkel zwischen optischer Achse und Ziel."""
    return math.degrees(math.atan(dx_px / f_px))


def oeffne_kamera():
    # Belichtung darf die Bildrate nicht senken (C270, sonst 15-25 fps bei wenig Licht).
    # Name ab neueren Kerneln; geht nach jedem Neustart verloren, deshalb hier bei jedem Start.
    try:
        subprocess.run(["v4l2-ctl", "-d", f"/dev/video{KAMERA}", "-c", "exposure_dynamic_framerate=0"],
                       capture_output=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        pass
    cap = cv2.VideoCapture(KAMERA, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, BREITE)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HOEHE)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)   # 2 Puffer = 30 fps, mit 1 Puffer gemessen nur 19 fps
    cap.set(cv2.CAP_PROP_FPS, 30)
    if not cap.isOpened():
        raise RuntimeError("Kamera nicht gefunden. Prüfen mit: v4l2-ctl --list-devices")
    return cap


# ---------------- Modi ----------------
def servo_test():
    pca = PCA9685(I2C_BUS, PCA_ADDR)
    pan = Servo(pca, KANAL_PAN, GRENZEN_PAN, MITTE_PAN)
    tilt = Servo(pca, KANAL_TILT, GRENZEN_TILT, MITTE_TILT)
    try:
        for w in (MITTE_PAN, MITTE_PAN - 30, MITTE_PAN + 30, MITTE_PAN):
            print(f"Pan {w:.0f}°")
            pan.setze(w)
            time.sleep(1)
        for w in (MITTE_TILT, MITTE_TILT - 15, MITTE_TILT + 15, MITTE_TILT):
            print(f"Tilt {w:.0f}°")
            tilt.setze(w)
            time.sleep(1)
    finally:
        pca.aus(KANAL_PAN)
        pca.aus(KANAL_TILT)
        pca.close()


def hsv_einstellen():
    cap = oeffne_kamera()
    fenster = "HSV einstellen (q = fertig)"
    cv2.namedWindow(fenster)
    namen = ["H min", "S min", "V min", "H max", "S max", "V max"]
    for name, start in zip(namen, HSV_UNTEN + HSV_OBEN):
        cv2.createTrackbar(name, fenster, start, 179 if name.startswith("H") else 255, lambda v: None)
    try:
        while True:
            ok, bild = cap.read()
            if not ok:
                break
            werte = [cv2.getTrackbarPos(n, fenster) for n in namen]
            ziel, maske = finde_ziel(bild, werte[:3], werte[3:])
            if ziel:
                cv2.circle(bild, (int(ziel[0]), int(ziel[1])), 8, (0, 0, 255), 2)
            cv2.imshow(fenster, bild)
            cv2.imshow("Maske", maske)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                print(f"HSV_UNTEN = {tuple(werte[:3])}\nHSV_OBEN = {tuple(werte[3:])}")
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


def regle_alt(pan, tilt, ex, ey, t, gesperrt_bis):
    """Regler bis 06.12.2026: I-Regler auf den Bildfehler, Sakkade auf die aktuelle Position."""
    if t < gesperrt_bis:
        return "suppression", gesperrt_bis
    # Anti-Windup: Achse am Anschlag zählt nicht, sonst löst ein unerreichbares Ziel Sakkaden aus
    ex_r = 0.0 if pan.am_anschlag(RICHTUNG_PAN * ex) else ex
    ey_r = 0.0 if tilt.am_anschlag(RICHTUNG_TILT * ey) else ey
    fehler = math.hypot(ex_r, ey_r)
    if fehler > SAKKADE_AB_GRAD:
        modus, g = "sakkade", 1.0          # ganzer Sprung, dann Suppression
        gesperrt_bis = t + SUPPRESSION_S
    elif fehler > TOTZONE_GRAD:
        modus, g = "folge", G_FOLGE        # u_k = u_{k-1} + g * e_k (I-Regler)
    elif math.hypot(ex, ey) > TOTZONE_GRAD:
        modus, g = "anschlag", 0.0         # Ziel liegt außerhalb des Bereichs
    else:
        modus, g = "fixation", 0.0
    pan.setze(pan.winkel + RICHTUNG_PAN * g * ex_r)
    tilt.setze(tilt.winkel + RICHTUNG_TILT * g * ey_r)
    return modus, gesperrt_bis


def regle_praediktiv(achsen, t, dt, gesperrt_bis, zustand):
    """Prädiktiver Regler (Smith-Prädiktor-Idee): Die Totzeit wird mit dem Servoverlauf herausgerechnet.

    achsen: Liste von (servo, schaetzer). Vorhergesagter Fehler je Achse in Servograd:
        e_p = theta(jetzt) - u = theta_bild + v * Latenz - u
    Folge:   u_k = u_{k-1} + G_PRAED * e_p + v * dt   (Vorsteuerung mit der Zielgeschwindigkeit)
    Sakkade: u = theta_bild + v * (Latenz + Flugzeit), danach Suppression mit reiner Vorsteuerung.
    Fixation mit Hysterese: Eintritt bei |e_p| < TOTZONE und ruhigem Ziel, Austritt erst bei
    |e_p| > FIXATION_HALTEN_GRAD oder |v| > FIXATION_HALTEN_V. zustand["fixiert"] merkt sich den Modus.
    """
    if t < gesperrt_bis:
        zustand["fixiert"] = False
        for servo, sch in achsen:          # nach der Sakkade weiter mit Zielgeschwindigkeit
            servo.setze(servo.winkel + sch.v_nutzbar * dt)
        return "suppression", gesperrt_bis

    ep = []
    for servo, sch in achsen:
        e = sch.winkel_in(LATENZ_S) - servo.winkel
        # Ziel bremst oder kehrt um: Das Auge ist dem Ziel voraus (Fehler gegen die Bewegungsrichtung).
        # Dann ist die geschätzte Geschwindigkeit zu groß, sie wird schnell abgebaut.
        if e * sch.v < 0 and abs(e) > TOTZONE_GRAD:
            sch.v *= 0.5
            e = sch.winkel_in(LATENZ_S) - servo.winkel
        ep.append(0.0 if servo.am_anschlag(e) else e)      # Anti-Windup
    fehler = math.hypot(*ep)
    v_roh = math.hypot(*(sch.v for _, sch in achsen))
    if zustand["fixiert"]:
        if fehler <= FIXATION_HALTEN_GRAD and v_roh <= FIXATION_HALTEN_V:
            # Mikrosakkade: Der gefilterte Restfehler bleibt über der Totzone -> ein kleiner Sprung
            # direkt auf das geschätzte Ziel, ohne Suppression. Beim Menschen korrigieren
            # Mikrosakkaden ebenfalls langsames Abdriften während der Fixation.
            if fehler > TOTZONE_GRAD:
                if t - zustand["rest_seit"] > MIKROSAKKADE_S:
                    for (servo, sch), e in zip(achsen, ep):
                        if e != 0.0:
                            servo.setze(sch.theta)
                    zustand["rest_seit"] = t
                    return "mikrosakkade", gesperrt_bis
            else:
                zustand["rest_seit"] = t
            return ("anschlag" if zustand["anschlag"] else "fixation"), gesperrt_bis
        zustand["fixiert"] = False

    if fehler > SAKKADE_AB_GRAD:
        for (servo, sch), e in zip(achsen, ep):
            if e == 0.0:
                continue
            if e * sch.v < 0:              # Vorhersage lag falsch: ohne Vorhalt springen, v verwerfen
                sch.v = 0.0
            servo.setze(sch.winkel_in(LATENZ_S + SAKKADE_FLUG_S))
        return "sakkade", t + SUPPRESSION_S
    if fehler > TOTZONE_GRAD or v_roh > V_FIXATION:
        for (servo, sch), e in zip(achsen, ep):
            if e != 0.0 or not servo.am_anschlag(sch.v_nutzbar):
                servo.setze(servo.winkel + G_PRAED * e + sch.v_nutzbar * dt)
        return "folge", gesperrt_bis
    # Ruhe: Auch wenn eine Achse am Anschlag steht (Ziel dort unerreichbar), gilt die Fixation
    # mit Hysterese für die erreichbaren Achsen. Sonst zappelt Pan, während Tilt anliegt (Messung 7).
    gesamt = math.hypot(*(sch.winkel_in(LATENZ_S) - servo.winkel for servo, sch in achsen))
    zustand["anschlag"] = gesamt > TOTZONE_GRAD
    zustand["fixiert"] = True
    zustand["rest_seit"] = t
    return ("anschlag" if zustand["anschlag"] else "fixation"), gesperrt_bis


def tracking(log_datei, anzeige=True):
    pca = PCA9685(I2C_BUS, PCA_ADDR)
    pan = Servo(pca, KANAL_PAN, GRENZEN_PAN, MITTE_PAN)
    tilt = Servo(pca, KANAL_TILT, GRENZEN_TILT, MITTE_TILT)
    sch_pan, sch_tilt = Zielschaetzer(), Zielschaetzer()
    zustand = {"fixiert": False, "rest_seit": 0.0, "anschlag": False}
    achsen = [(pan, sch_pan), (tilt, sch_tilt)]
    cap = oeffne_kamera()
    breite = cap.get(cv2.CAP_PROP_FRAME_WIDTH) or BREITE
    # Brennweite in Pixeln aus dem Bildwinkel: f_x = (B/2) / tan(HFOV/2)
    fx = (breite / 2) / math.tan(math.radians(HFOV_GRAD / 2))
    fy = fx  # quadratische Pixel angenommen

    log = open(log_datei, "w", newline="")
    schreiber = csv.writer(log)
    # Jedes Bild wird gespeichert (auch "verloren" und "suppression"), damit Bildrate und
    # Sperrzeiten in der Auswertung stimmen. Ballposition und Fleckgröße zeigen Fehlerkennungen.
    schreiber.writerow(["t_s", "modus", "fehler_x_grad", "fehler_y_grad", "pan_grad", "tilt_grad",
                        "ball_x_px", "ball_y_px", "flaeche_px", "v_pan_grad_s", "v_tilt_grad_s"])
    print(f"Regler: {'prädiktiv' if PRAEDIKTION else 'alt (I-Regler)'}")

    t0 = time.monotonic()
    t_vorher, zuletzt_gesehen = 0.0, 0.0
    gesperrt_bis = 0.0
    try:
        while True:
            ok, bild = cap.read()
            if not ok:
                break
            jetzt = time.monotonic()
            t = jetzt - t0
            dt, t_vorher = t - t_vorher, t
            h_px, b_px = bild.shape[:2]
            ziel, _ = finde_ziel(bild, HSV_UNTEN, HSV_OBEN)
            ex = ey = float("nan")

            if ziel is not None:
                ex = pixel_zu_grad(ziel[0] - b_px / 2, fx)
                ey = pixel_zu_grad(ziel[1] - h_px / 2, fy)

            if not PRAEDIKTION:
                if ziel is None:
                    modus = "verloren"
                else:
                    modus, gesperrt_bis = regle_alt(pan, tilt, ex, ey, t, gesperrt_bis)
            else:
                if ziel is None:
                    modus = "verloren"
                    zustand["fixiert"] = False
                    if t - zuletzt_gesehen > VERLOREN_RESET_S:
                        sch_pan.reset()
                        sch_tilt.reset()
                    else:
                        # Kurz verloren: dorthin schauen, wo der Ball zuletzt geschätzt war (ohne Vorhalt)
                        for servo, sch in achsen:
                            if sch.theta is not None:
                                servo.setze(servo.winkel + G_PRAED * (sch.theta - servo.winkel))
                else:
                    zuletzt_gesehen = t
                    am_rand = not (RAND_PX <= ziel[0] < b_px - RAND_PX and RAND_PX <= ziel[1] < h_px - RAND_PX)
                    if t >= gesperrt_bis and not am_rand:
                        # Bild zeigt die Stellung von vor der Latenz: Zielwinkel = u(t - L) + R * e
                        t_bild = jetzt - LATENZ_S
                        sch_pan.messen(t, pan.winkel_um(t_bild) + RICHTUNG_PAN * ex)
                        sch_tilt.messen(t, tilt.winkel_um(t_bild) + RICHTUNG_TILT * ey)
                    else:
                        # Während der Suppression ist das Bild verwischt und passt nicht zum Verlauf.
                        # Am Bildrand ist nur ein Teil des Balls sichtbar, der Schwerpunkt verschoben.
                        sch_pan.vorhersagen(t)
                        sch_tilt.vorhersagen(t)
                    if sch_pan.theta is None or sch_tilt.theta is None or (am_rand and t >= gesperrt_bis):
                        # Keine brauchbare Schätzung, oder Ball am Bildrand (Filter bekommt dort keine
                        # Messung, die Schätzung wäre veraltet; Messung 8 bei 24,3 s): alter Regler
                        modus, gesperrt_bis = regle_alt(pan, tilt, ex, ey, t, gesperrt_bis)
                    else:
                        modus, gesperrt_bis = regle_praediktiv(achsen, t, dt, gesperrt_bis, zustand)

            bx, by, fl = (f"{ziel[0]:.0f}", f"{ziel[1]:.0f}", f"{ziel[2]:.0f}") if ziel else ("", "", "")
            schreiber.writerow([f"{t:.3f}", modus, f"{ex:.2f}", f"{ey:.2f}",
                                f"{pan.winkel:.1f}", f"{tilt.winkel:.1f}", bx, by, fl,
                                f"{sch_pan.v:.1f}", f"{sch_tilt.v:.1f}"])

            if anzeige:
                if ziel:
                    cv2.circle(bild, (int(ziel[0]), int(ziel[1])), 8, (0, 0, 255), 2)
                cv2.drawMarker(bild, (b_px // 2, h_px // 2), (255, 255, 255), cv2.MARKER_CROSS, 20, 1)
                cv2.putText(bild, modus, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                cv2.imshow("Bionisches Auge (q = Ende)", bild)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        log.close()
        try:
            # Langsam zur Mitte, damit der nächste Start nicht ruckt (SG90 meldet keine Position)
            pan.fahre_langsam(MITTE_PAN)
            tilt.fahre_langsam(MITTE_TILT)
        except (OSError, KeyboardInterrupt):
            pass
        pca.aus(KANAL_PAN)
        pca.aus(KANAL_TILT)
        pca.close()
        cv2.destroyAllWindows()
        print(f"Messdaten gespeichert in {log_datei}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Bionisches Auge: Pan-Tilt-Tracking mit Sakkaden")
    p.add_argument("--test", action="store_true", help="nur Servos testen")
    p.add_argument("--hsv", action="store_true", help="Farbschwelle einstellen")
    p.add_argument("--log", default="messung.csv", help="CSV-Datei für Messdaten")
    p.add_argument("--ohne-anzeige", action="store_true", help="kein Bildfenster (z. B. über SSH)")
    p.add_argument("--alt", action="store_true", help="alter Regler ohne Vorhersage (zum Vergleich)")
    a = p.parse_args()
    if a.alt:
        PRAEDIKTION = False
    if a.test:
        servo_test()
    elif a.hsv:
        hsv_einstellen()
    else:
        tracking(a.log, anzeige=not a.ohne_anzeige)
