#!/usr/bin/env python3
"""
Findet heraus, warum kamera_test.py weniger fps zeigt als die Kamera liefert.
Misst 6 Varianten: Puffer 1 / 2 / 4, jeweils ohne und mit Fenster.
Aufruf: python3 kamera_tempo.py   (dauert ca. 30 s, Fenster blitzt kurz auf)
"""
import time
import cv2

KAMERA = 0
N = 120                      # Bilder pro Messung (ca. 4 s bei 30 fps)


def messen(puffer, anzeigen):
    cap = cv2.VideoCapture(KAMERA, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)               # Bildrate ausdrücklich anfordern
    cap.set(cv2.CAP_PROP_BUFFERSIZE, puffer)    # Anzahl Treiberpuffer
    for _ in range(10):                         # Anlaufen lassen
        cap.read()

    t_lesen = 0.0
    t0 = time.monotonic()
    for _ in range(N):
        a = time.monotonic()
        ok, bild = cap.read()
        t_lesen += time.monotonic() - a         # Wartezeit auf das nächste Bild
        if not ok:
            print("Kein Bild erhalten.")
            break
        if anzeigen:
            cv2.imshow("Tempotest", bild)
            cv2.waitKey(1)
    dauer = time.monotonic() - t0
    cap.release()
    cv2.destroyAllWindows()
    cv2.waitKey(1)

    print(f"Puffer {puffer}, Fenster {'ja  ' if anzeigen else 'nein'}: "
          f"{N / dauer:5.1f} fps   read() im Mittel {1000 * t_lesen / N:5.1f} ms")


for puffer in (1, 2, 4):
    for anzeigen in (False, True):
        messen(puffer, anzeigen)
