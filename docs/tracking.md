# Erste Tracking-Tests mit Kamera (03.12.2026)

Die C270 sitzt jetzt auf dem Pan-Tilt-Halter, und der Regelkreis läuft zum ersten Mal auf der Hardware. Dieses Protokoll beschreibt, welche Probleme dabei auftraten und wie sie gelöst wurden.

## 1. Bildrate: 19 statt 30 fps

`kamera_test.py` zeigte nur 15 bis 20 fps. Die Kamera selbst liefert aber 30 fps, wie ein Test ohne OpenCV zeigt:

```bash
v4l2-ctl -d /dev/video0 --set-fmt-video=width=640,height=480,pixelformat=YUYV --stream-mmap --stream-count=150
```

Um die Ursache einzugrenzen, misst [`src/kamera_tempo.py`](../src/kamera_tempo.py) die Bildrate mit 1, 2 und 4 Treiberpuffern, jeweils mit und ohne Bildfenster:

| Puffer | Fenster | Bildrate | `read()` im Mittel |
|---|---|---|---|
| 1 | ja | 19,4 fps | 49,3 ms |
| 2 | nein | 30,0 fps | 33,3 ms |
| 2 | ja | 30,0 fps | 31,4 ms |
| 4 | nein | 30,0 fps | 33,3 ms |
| 4 | ja | 30,0 fps | 31,4 ms |

**Ursache:** Mit nur einem Puffer verwirft der Treiber ein neues Bild, wenn das Programm das alte noch nicht abgeholt hat. `read()` wartet dann auf das übernächste Bild. Das Fenster bremst dagegen nicht.

**Lösung:** In `kamera_test.py` und `bionisches_auge.py` jetzt `CAP_PROP_BUFFERSIZE = 2` und `CAP_PROP_FPS = 30`. Die Verzögerung steigt dadurch kaum, weil `read()` im Mittel ohnehin auf die Kamera wartet.

## 2. Tilt lief vom Ball weg

Pan folgte dem Ball sofort. Tilt bewegte sich dagegen vom Ball weg, der Fehler wurde also größer statt kleiner. Im Bild zählt y nach unten positiv. Ob ein größerer Servowinkel die Kamera nach oben oder unten kippt, hängt vom Einbau ab.

**Lösung:** `RICHTUNG_TILT` von `1` auf `-1`. Danach folgte auch Tilt.

## 3. Zucken: Verstärkung zu hoch

Mit beiden Achsen richtig folgte das Auge, zuckte aber stark. Zwei Annahmen im Skript verstärkten sich gegenseitig.

**Bildwinkel zu groß angenommen.** Das Skript rechnete mit $\mathrm{HFOV} = 60°$. Logitech gibt für die C270 etwa 55° diagonal an, bei 4:3 sind das horizontal etwa 45° (Annahme, noch nicht gemessen). Die Brennweite in Pixeln ist

$$f_x = \frac{B/2}{\tan(\mathrm{HFOV}/2)}$$

mit der Bildbreite $B = 640$ px. Bei 60° ergibt sich $f_x \approx 554$ px, bei 45° dagegen $f_x \approx 768$ px. Das Skript schätzte jeden Winkelfehler also etwa 1,4-mal zu groß. Die wirksame Verstärkung war damit nicht 0,4, sondern

$$g_\mathrm{eff} \approx 0{,}4 \cdot 1{,}39 \approx 0{,}56$$

**Totzeit länger als angenommen.** Bild holen, auswerten und die Servobewegung dauern zusammen vermutlich 3 bis 4 Bilder. Für den I-Regler $u_k = u_{k-1} + g \cdot e_k$ mit $d$ Bildern Totzeit lautet die charakteristische Gleichung $z^{d+1} - z^d + g = 0$. Daraus folgen diese Stabilitätsgrenzen:

| Totzeit $d$ (Bilder à 33 ms) | stabil für $g <$ |
|---|---|
| 2 | 0,618 |
| 3 | 0,445 |
| 4 | 0,347 |

Mit $g_\mathrm{eff} \approx 0{,}56$ lag der Kreis bei 3 bis 4 Bildern Totzeit über der Grenze und schwang.

**Lösung:** `HFOV_GRAD = 45` und `G_FOLGE = 0,25`. Damit bleibt der Kreis auch bei 4 Bildern Totzeit stabil. Das Folgen wird etwas langsamer, aber ruhiger.

## 4. Offenes Problem: Tilt-Servo blockiert

Der Tilt-Servo brummt zeitweise, bewegt sich nicht mehr und läuft erst nach einer Pause wieder. Das trat schon bei der [Inbetriebnahme](inbetriebnahme.md) einmal auf.

Das Kameragewicht ist wahrscheinlich nicht die Ursache. Bei etwa 75 g und 2,5 cm Hebel ergibt sich

$$M = m \cdot g \cdot r \approx 0{,}075\,\mathrm{kg} \cdot 9{,}81\,\mathrm{m/s^2} \cdot 0{,}025\,\mathrm{m} \approx 0{,}018\,\mathrm{N\,m}$$

Das sind etwa 10 % des SG90-Haltemoments (ca. 0,18 N·m laut Datenblatt).

Nächste Prüfungen, jeweils ohne Strom:
- Ist die M3-Schraube am Gegenlager zu fest angezogen?
- Stößt die Kamera, die Gabel oder die lange M3-Schraube irgendwo an?
- Zieht das USB-Kabel der Kamera?
- Test ohne Kamera mit `servo_einzeln.py 1` bei 90°, 70° und 110°. Brummt der Servo auch ohne Kamera, wird er gegen den Ersatz-SG90 getauscht.

## 5. Nächste Schritte

- Tilt-Blockade beheben, dabei den Winkel notieren, bei dem der Servo brummt.
- Messungen mit [`src/plot_messung.py`](../src/plot_messung.py) auswerten: einmal mit Zucken, einmal mit $g = 0{,}25$.
- Bildwinkel mit `kamera_test.py` und Maßband messen, statt ihn anzunehmen.
- Prüfen, ob die Kamera bei 90° gerade nach vorne schaut.
- Beim Programmstart springen die Servos auf 90°, weil ein SG90 seine Position nicht zurückmeldet. Idee: beim Beenden langsam auf 90° zurückfahren und erst dann abschalten.
