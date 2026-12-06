# Tracking-Tests mit Kamera (03.12. und 06.12.2026)

Die C270 sitzt jetzt auf dem Pan-Tilt-Halter, und der Regelkreis läuft zum ersten Mal auf der Hardware. Dieses Protokoll beschreibt, welche Probleme dabei auftraten und wie sie gelöst wurden. Teil A (03.12.) bringt den einfachen I-Regler zum Laufen. Teil B (06.12.) ersetzt ihn durch einen prädiktiven Regler und vergleicht beide mit Messungen.

Alle Messdateien liegen in [`data/messungen/`](../data/messungen/), die Plots in [`media/`](../media/). Erzeugt wurden die Plots mit [`src/plot_messung.py`](../src/plot_messung.py).

# Teil A: Der I-Regler läuft (03.12.2026)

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

# Teil B: Prädiktiver Regler (06.12.2026)

## 4. Ausgangslage: Tilt am Anschlag, Sakkaden-Ketten

Messung 3 zeigte, dass Tilt fast die ganze Zeit am Anschlag bei 125° stand. Der Grund: Mit montierter Kamera schaut das Auge erst bei **Tilt 110°** geradeaus, nicht bei 90°. Bei 90° ist die Kamera nach unten geneigt. Der Ball lag deshalb oft außerhalb des erreichbaren Bereichs. Der bleibende Tilt-Fehler ging in den Gesamtfehler $\sqrt{e_x^2 + e_y^2}$ ein und löste immer wieder Sakkaden aus. Pan zuckte dadurch mit, und das Auge war etwa 17 von 32 s durch die Suppression blind.

**Neu vermessen (mit Kamera):** Tilt ist frei von 80° (unten begrenzt die Box) bis 135°. Ein größerer Winkel kippt die Kamera nach oben.

| Achse | mechanisch frei | Software-Grenzen | Mitte (Blick geradeaus) |
|---|---|---|---|
| Pan | 0° bis 180° | 10° bis 170° | 90° |
| Tilt | 80° bis 135° | 85° bis 130° | 110° |

**Korrekturen (Stufe 1):**
- Tilt-Grenzen 85–130°, beide Servos starten in der Mitte und fahren beim Beenden langsam dorthin zurück.
- **Anti-Windup:** Eine Achse, die am Anschlag steht, zählt nicht mehr für die Sakkaden-Entscheidung. Ein unerreichbares Ziel löst so keine Sakkaden mehr aus. Neuer Modus `anschlag`.
- Die CSV enthält jetzt jedes Bild, auch `verloren` und `suppression`, dazu die Ballposition in Pixeln. Erst damit lassen sich Bildrate und Zeitanteile richtig auswerten.

## 5. Messung 4: Wo der I-Regler an seine Grenze kommt

![Messung 4: alter Regler](../media/messung_4.webp)

Messung 4 (alter Regler, 46 s) zeigt die Grenzen des I-Reglers deutlich:
- **Totzeit:** Ein Servobefehl wird erst etwa 3 Bilder später im Bild sichtbar, also nach etwa 100 bis 120 ms.
- **Folgefehler wächst mit der Ballgeschwindigkeit.** Für einen I-Regler mit Totzeit erwartet man ungefähr $e \approx v \cdot T / g$. Bei schnellen Bewegungen läuft das Auge deshalb immer hinterher.
- **Sakkaden landen hinter dem Ball.** Sie springen dorthin, wo der Ball vor 100 ms war. Im Plot sieht man das als Treppen.

Der Mensch löst dasselbe Problem mit Vorhersage: Die Folgebewegung schätzt die Geschwindigkeit des Ziels, und Sakkaden zielen dorthin, wo das Ziel nach dem Sprung sein wird.

## 6. Idee: Totzeit herausrechnen und Geschwindigkeit schätzen

Der prädiktive Regler (Stufe 2) nutzt zwei Bausteine, die nach dem Prinzip des Smith-Prädiktors zusammenarbeiten.

**1. Zielwinkel aus dem Servoverlauf.** Das Bild zeigt die Welt, wie sie vor der Latenz $L$ war. Das Skript merkt sich deshalb, welchen Winkel es den Servos wann befohlen hat. Daraus ergibt sich der Zielwinkel in Servograd:

$$\theta_\mathrm{mess} = u(t - L) + R \cdot e$$

Dabei ist $u(t - L)$ der Servowinkel zu dem Zeitpunkt, den das Bild zeigt, $e$ der Blickfehler im Bild und $R$ das Vorzeichen der Achse.

**2. Alpha-Beta-Filter je Achse.** Er glättet $\theta$ und schätzt die Zielgeschwindigkeit $v$. Mit dem Residuum $r = \theta_\mathrm{mess} - \hat\theta$ und der Zeit $\Delta t$ seit der letzten Messung gilt

$$\hat\theta \leftarrow \hat\theta + \alpha \, r, \qquad \hat v \leftarrow \hat v + \beta \, \frac{r}{\Delta t}$$

**Regelgesetz.** Daraus folgt der vorhergesagte Fehler $e_p = \hat\theta + \hat v \, L - u$. Damit arbeiten die drei Betriebsarten so:

| Betriebsart | Gesetz |
|---|---|
| Folgebewegung | $u_k = u_{k-1} + G_\mathrm{präd} \cdot e_p + K \, \hat v \, \Delta t$ (Vorsteuerung mit der Zielgeschwindigkeit) |
| Sakkade | Sprung auf $\hat\theta + \hat v \, (L + t_\mathrm{Flug})$, danach Suppression mit reiner Vorsteuerung |
| Fixation | keine Bewegung, mit Hysterese. Bleibt ein Restfehler länger als 0,3 s, korrigiert eine Mikrosakkade |

Der alte Regler bleibt mit `python3 bionisches_auge.py --alt` erhalten, für Vergleiche.

## 7. Fehlersuche in fünf Stufen

Jede Stufe wurde auf dem Jetson gemessen und zusätzlich in einer Simulation mit virtueller Uhr, Bildverzögerung, Servogeschwindigkeit, Servospiel und Rauschen nachgestellt.

| Stufe | Messung | Befund | Korrektur |
|---|---|---|---|
| 2 | 5 | Pan glatt ohne Treppen, aber **Tilt fuhr dreimal vom Ball weg** | siehe unten (a) |
| 3 | 6 | Tilt läuft nicht mehr weg, bei Bewegung deutlich genauer, aber in Ruhe unruhig | Vorsteuerung erst ab 6 °/s, Fixation mit Hysterese, Mikrosakkade |
| 4 | 7 | **Pan pendelt mit ca. 3,5 Hz und ±2°** | siehe unten (b) |
| 5 | 8 | Pendeln weg, aber Tilt fuhr einmal kurz weg, als der Ball am oberen Bildrand war | am Bildrand der alte Regler (c) |
| 5b | 9 | kein Wegfahren mehr, ruhig und genauer als der alte Regler | aktueller Stand |

![Messung 5: Tilt fährt vom Ball weg](../media/messung_5.webp)

**(a) Messung 5: falsches $\Delta t$ im Filter.** Nach einer Suppression (0,25 s ohne Messung) teilte der Filter das Residuum durch ein einziges Bild (33 ms) statt durch die ganze Lücke. Die geschätzte Tilt-Geschwindigkeit sprang auf bis zu −99 °/s, und die Vorsteuerung fuhr das Auge vom Ball weg. Dazu kam ein verfälschter Schwerpunkt, wenn der Ball nur halb im Bild war. Korrekturen:
- $\Delta t$ seit der letzten echten Messung
- keine Filtermessung in den äußeren 25 px des Bildes
- $\hat v$ erst nach 4 Messungen nutzen und nur zu 80 % vorsteuern
- $\hat v$ halbieren, wenn das Auge dem Ziel voraus ist
- bei falscher Richtung Sakkade ohne Vorhalt

Die Simulation reproduzierte den Fehler: Steigt der Ball über die Tilt-Reichweite und fällt schnell zurück, verliert Stufe 2 den Ball. Mit Stufe 3 tritt der Fehler nicht mehr auf.

![Messung 7: Pan pendelt](../media/messung_7.webp)

**(b) Messung 7: Grenzzyklus.** Der Bildfehler folgte dem Pan-Befehl erst nach 3 bis 4 Bildern, das Modell nahm 3 an. Mit zu kurz angenommener Latenz und hohem $\beta$ schaukelt sich der Kreis auf. Die Simulation zeigte das Pendeln, sobald die echte Totzeit größer ist als angenommen. $\beta$ erwies sich als wichtigster Hebel. Korrektur: $L = 0{,}115$ s, $G_\mathrm{präd} = 0{,}3$, $\beta = 0{,}07$ statt 0,10 s, 0,35 und 0,15.

**(c) Messung 8: Ball am Rand.** Am Bildrand bekommt der Filter keine Messungen, die Schätzung veraltet. Dort übernimmt jetzt der alte, direkte Regler.

## 8. Ergebnis: alter Regler gegen Stufe 5b

![Messung 9: prädiktiver Regler, Stufe 5b](../media/messung_9.webp)

Messung 9 (52 s, 30 fps): Folgebewegung 76 % der Zeit, Fixation 6 %, nur 1 Sakkade. In keinem Bild fährt Pan oder Tilt vom Ball weg.

**Ruhe**

| | alter Regler (M4) | Stufe 5b (M9) |
|---|---|---|
| Pan-Unruhe (Abweichung vom gleitenden Mittel über 9 Bilder) | 0,28° | 0,31° |
| Pan-Bewegung bei ruhigem Ball | 0,11° pro Bild | 0,11° pro Bild |
| Fehler bei ruhigem Ball | 0,66° | 0,70° |

**Genauigkeit bei Bewegung** (mittlerer Pan-Fehler)

| Ballgeschwindigkeit | alter Regler (M4) | Stufe 5b (M9) |
|---|---|---|
| 0–5 °/s | 0,86° | 0,87° |
| 5–15 °/s | 1,70° | 1,53° |
| 15–30 °/s | 3,15° | 2,28° (−28 %) |
| 30–60 °/s | 4,58° | 3,31° (−28 %) |
| über 60 °/s | keine Daten | 6,9° |

**Fazit:** Der prädiktive Regler ist so ruhig wie der alte und bei schneller Bewegung etwa 28 % genauer. Stufe 3 war bei Bewegung noch genauer (bis 40 %), aber in Ruhe unruhig. $\beta$ zwischen 0,07 und 0,15 ist der Kompromiss zwischen Ruhe und Nachführgenauigkeit.

**Einschränkung:** Der Ball wurde in jedem Lauf von Hand anders bewegt. Die Vergleiche sind deshalb nur grob. Für eine saubere Aussage braucht es dieselbe Bewegung in jedem Lauf, zum Beispiel ein Pendel.

## 9. Tilt-Servo blockiert

Der Tilt-Servo brummte am 02.12., 03.12. und 06.12. zeitweise, bewegte sich nicht mehr und lief erst nach einer Pause wieder. Wahrscheinliche Ursache: Das Tracking hielt Tilt dauerhaft gegen den Anschlag, weil die Mitte falsch angenommen war (siehe Abschnitt 4). Die neuen Grenzen und das Anti-Windup sollen das verhindern. Ob das reicht, zeigen die nächsten Läufe.

Das Kameragewicht ist dagegen nicht die Ursache. Bei etwa 75 g und 2,5 cm Hebel ergibt sich

$$M = m \cdot g \cdot r \approx 0{,}075\,\mathrm{kg} \cdot 9{,}81\,\mathrm{m/s^2} \cdot 0{,}025\,\mathrm{m} \approx 0{,}018\,\mathrm{N\,m}$$

Das sind etwa 10 % des SG90-Haltemoments (ca. 0,18 N·m laut Datenblatt). Falls es wieder auftritt: M3-Gegenlager, Anstoßen und USB-Kabel prüfen, sonst den Ersatz-SG90 einbauen.

## 10. Nächste Schritte

- **Bildwinkel messen** statt annehmen. Die Messungen deuten an (unsicher), dass er etwas kleiner als 45° ist. Ein Skalenfehler verfälscht Fehler und Geschwindigkeit. Messung: `kamera_test.py` starten, Kamera im Abstand $a$ auf eine Wand richten, den Abstand $b$ der roten Randlinien messen, dann gilt $\mathrm{HFOV} = 2 \arctan\left(\frac{b}{2a}\right)$.
- **Totzeit genauer bestimmen**, zum Beispiel mit einem Sprung im Bild.
- **Alt und neu mit derselben Bewegung vergleichen**, zum Beispiel mit einem Pendel.
- Bei Pan am Anschlag zeigt der Modus manchmal `folge` statt `anschlag`. Das betrifft nur die Beschriftung, der Servo bleibt richtig stehen.
