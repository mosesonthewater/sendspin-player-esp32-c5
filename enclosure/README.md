# 3D-Druck-Gehäuse – Sendspin-Audioplayer (ESP32-C5)

Parametrisches, stützfreies Gehäuse ohne Schrauben für die Platine Rev. A (`88 × 56 × 1,6 mm`), abgestimmt auf `0,4 mm` Düse und `0,2 mm` Schichthöhe (z. B. PLA auf Bambu Lab P2S). Alle Koordinaten sind direkt aus [`hardware/Sendspin-Player.kicad_pcb`](../hardware/Sendspin-Player.kicad_pcb) abgeleitet.

**Grundkörper zusammengebaut:** `93,3 × 61,3 × 26,0 mm` (mit `17,8-mm`-Deckel, zzgl. seitlicher Schnappverschlüsse)

## Konstruktionsmerkmale

- **Werkzeuglose Montage:** Zwei seitliche Feder-Schnappverschlüsse mit Griffrillen (spannungsfrei im geschlossenen Zustand, geringe Biegedehnung für PLA). Vier verjüngte Zentrierzapfen im Unterteil und vier Klemmsäulen im Deckel fixieren die Platine beim Schließen spielfrei.
- **Belüftung:** Geschlossener Deckel gegen Staubeintrag von oben; seitlich je `6` vertikale Lüftungsschlitze neben den Verschlüssen sowie `6` Boden-Einlassschlitze.
- **Rückwand-Ausschnitte:** Passgenau für `RJ45` (`HR911105A`), `USB-C` (mit Steckertasche), `RP-SMA`-Antennenbuchse (`Ø 6,7 mm`, `2,4 mm` Wandstärke, innenliegende `8,3-mm`-Sechskant-Verdrehsicherung `0,8 mm` tief), `Toslink` (`DLT2180`, Durchbruch `11,2 × 12,8 mm` + äußere Steckertasche `12,2 × 13,8 mm`) und `3,5-mm`-Klinke (`PJ-320D`, mit `Ø 10,5-mm`-Eintauchtasche).
- **Toslink-Montageflansch (`DLT2180`):** Die passgenau ausgearbeitete Deckelöffnung umschließt den oberen Flansch (`7,0 × 8,0 mm` bei `Z = 17,8 mm`, `2,3 mm` hinter der Platinenkante, `19,3 mm` Gesamthöhe) formschlüssig. Dadurch stützt sich das Modul beim Stecken und Ziehen des Toslink-Kabels mechanisch am Gehäuse ab, sodass die Steckkräfte nicht allein auf die Lötstellen und die Platine wirken.
- **Koordinatensystem:** Rechtshändige Umrechnung aus KiCad (`X = kx`, `Y = 56,0 - ky`, `Z = kz`). Blick auf die Anschlusskante: von links nach rechts Klinke, Toslink, RP-SMA, USB-C, RJ45.

## Dateien in `enclosure/stl/`

Alle STL-Dateien liegen druckfertig auf `Z = 0` (Deckel mit der Sichtseite flach auf der Druckplatte).

| Datei | Beschreibung | Volumen (100 %) |
|---|---|---|
| [`stl/gehaeuse_unten.stl`](stl/gehaeuse_unten.stl) | Standard-Unterteil: RJ45, USB-C, RP-SMA + Hex-Sitz, Toslink + Steckertasche, Klinke, Seiten-/Bodenlüftung, Rastnasen | `26,82 cm³` |
| [`stl/gehaeuse_oben.stl`](stl/gehaeuse_oben.stl) | Standard-Deckel (`17,8 mm` über Platine): eng anliegende, innen konisch aufgeweitete Toslink-Aussparung (`7,5 × 8,5 mm` außen, `45°`-Fase, `1,5 mm` Überstand) + `D3`-LED | `17,25 cm³` |
| [`stl/gehaeuse_oben_hoch.stl`](stl/gehaeuse_oben_hoch.stl) | Alternative: komplett geschlossener Deckel (`22,2 mm` über Platine, `0,7 mm` Luft über `19,3 mm` `DLT2180`) + Trichterfase an `D3` | `21,97 cm³` |
| [`stl/gehaeuse_unten_ohne_lan.stl`](stl/gehaeuse_unten_ohne_lan.stl) | Unterteil-Variante ohne RJ45-Öffnung (reiner WLAN-Betrieb) | `27,39 cm³` |
| [`stl/gehaeuse_unten_ohne_toslink.stl`](stl/gehaeuse_unten_ohne_toslink.stl) | Unterteil-Variante ohne Toslink-Öffnung (nur Klinke) | `27,20 cm³` |
| [`stl/gehaeuse_oben_mit_j4.stl`](stl/gehaeuse_oben_mit_j4.stl) | `17,8-mm`-Deckel mit Toslink-Aussparung und zusätzlichem Ausschnitt für Stiftleiste `J4` | `16,99 cm³` |
| [`stl/led_loetlehre_d3.stl`](stl/led_loetlehre_d3.stl) | U-förmige Löt-Abstandslehre (`7,8 mm` hoch) für einheitliche Höhe der `5-mm`-LED `D3` | `0,72 cm³` |

Alle drei Deckel-Varianten verwenden dieselbe Trennebene (`Z = 13,90 mm`) und passen ohne Anpassung auf jedes der Unterteile.

## Druckempfehlungen (PLA, `0,4 mm` Düse)

- **Druckplatte:** Textured PEI Plate
- **Schichthöhe:** `0,20 mm`
- **Wandlinien:** `3` (die seitlichen Federlaschen bestehen damit vollständig aus durchgehenden Außenbahnen)
- **Ober-/Unterschichten:** `5` / `5`
- **Füllung:** `15 %` Gyroid
- **Stützstrukturen:** Aus (sämtliche Überhänge und Schlitze sind stützfrei konstruiert)

## Montage

1. Status-LED `D3` auf gleichmäßige Höhe einlöten (`16,0 – 17,8 mm` über Platinenoberseite; optional mit `led_loetlehre_d3.stl`).
2. `RP-SMA`-Pigtail von innen durch die `Ø 6,7-mm`-Bohrung führen, Sechskantflansch in die Innentasche setzen, außen Unterlegscheibe und Mutter verschrauben, `U.FL`-Stecker auf `U6` setzen und Dualband-Antenne anschrauben.
3. Platine mit der Anschlusskante leicht schräg einführen und auf die vier Zentrierzapfen absetzen.
4. Deckel gerade aufsetzen und andrücken, bis beide Seitenverschlüsse einrasten. Zum Öffnen die geriffelten Griff-Laschen leicht nach außen ziehen und den Deckel abheben.

## Generator

Alle Maße und Varianten sind parametrisch in [`build_enclosure.py`](build_enclosure.py) definiert (benötigt `manifold3d`, `trimesh`, `numpy`, `matplotlib`):

```powershell
python enclosure/build_enclosure.py
```
