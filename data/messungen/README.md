# Messdaten der Tracking-Tests

Jede Datei ist ein Lauf von `src/bionisches_auge.py`. Auswerten mit:

```bash
python3 src/plot_messung.py data/messungen/messung_9.csv
```

| Datei | Datum | Regler | Was sie zeigt |
|---|---|---|---|
| `messung_1_zucken.csv` | 03.12.2026 | I-Regler, HFOV 60°, g = 0,4 | Zucken, Sakkaden in Ketten |
| `messung_3.csv` | 06.12.2026 | I-Regler, HFOV 45°, g = 0,25 | Tilt fast dauernd am Anschlag 125° |
| `messung_4.csv` | 06.12.2026 | I-Regler, Tilt-Mitte 110°, Anti-Windup | Referenz für den alten Regler |
| `messung_5.csv` | 06.12.2026 | prädiktiv, Stufe 2 | Tilt fährt dreimal vom Ball weg |
| `messung_6.csv` | 06.12.2026 | prädiktiv, Stufe 3 | genauer bei Bewegung, in Ruhe unruhig |
| `messung_7.csv` | 06.12.2026 | prädiktiv, Stufe 4 | Pan pendelt mit ca. 3,5 Hz |
| `messung_8.csv` | 06.12.2026 | prädiktiv, Stufe 5 | Pendeln weg, Ausreißer am Bildrand |
| `messung_9.csv` | 06.12.2026 | prädiktiv, Stufe 5b | aktueller Stand |

## Spalten

| Spalte | Bedeutung |
|---|---|
| `t_s` | Zeit seit Start in s |
| `modus` | `folge`, `sakkade`, `suppression`, `fixation`, `mikrosakkade`, `anschlag` oder `verloren` |
| `fehler_x_grad`, `fehler_y_grad` | Blickfehler im Bild in Grad (`nan`, wenn kein Ball) |
| `pan_grad`, `tilt_grad` | befohlener Servowinkel in Grad |
| `ball_x_px`, `ball_y_px`, `flaeche_px` | Ballschwerpunkt und Fläche im Bild (ab Messung 4) |
| `v_pan_grad_s`, `v_tilt_grad_s` | geschätzte Zielgeschwindigkeit in °/s (ab Messung 5) |

Bis Messung 3 enthält die Datei nur Bilder, in denen der Ball ausgewertet wurde. Bildrate und Zeitanteile sind dort deshalb zu niedrig. Ab Messung 4 steht jedes Bild in der Datei.

Der Ball wurde in jedem Lauf von Hand bewegt. Die Läufe sind deshalb nur grob vergleichbar.
