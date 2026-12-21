# Hardware – Schaltplan und Layout (Rev. A)

KiCad-10-Projekt für den Sendspin-Audioplayer auf Basis des **ESP32-C5-WROOM-1U-N8R8** (Dualband-WLAN `2,4 + 5 GHz`, Ethernet `W5500`, Versorgung über `USB-C`).

![Bestückte Platine, Blick auf die Anschlusskante](renders/schraeg_anschluesse.png)

| Datei | Inhalt |
|---|---|
| `Sendspin-Player.kicad_pro` | KiCad-Projektdatei |
| `Sendspin-Player.kicad_pcb` | Platine `88 × 56 mm`, 4 Lagen, geroutet, GND-Flächen gefüllt |
| `Sendspin-Player.kicad_dru` | Design-Regeln für die Fertigung (Bohrabstand `0,5 mm` zwischen Netzen, `0,254 mm` im selben Netz) |
| `renders/` | 3D-Ansichten der bestückten Platine (`oben`, `schräg`, `unten`) |
| `review/` | Grafikvergleich der Audio-Entkopplung (`SVG`) |
| `Sendspin.3dshapes/` | 3D-Modell des ESP32-C5-Moduls (Espressif, STEP) und vereinfachte Hüllkörper (VRML) |
| `production/gerber.zip` | Gerber- und Bohrdaten für die Fertigung |
| `production/bom.csv` | Stückliste für die SMD-Fertigung |
| `production/cpl.csv` | Bestückdatei (Positionen und korrigierte Drehungen) |
| `production/tht_manual.csv` | Liste der manuell zu bestückenden THT-Teile |
| `Sendspin-Player.kicad_sch` | Übersichtsblatt |
| `power.kicad_sch` | USB-C mit PTC, TVS, ESD-Schutz, Lastschalter (`TPS22918`), `3,3 V` digital/analog, `1,8 V` |
| `mcu.kicad_sch` | `ESP32-C5-WROOM-1U-N8R8`, Reset/Boot, I²C-Pull-ups, Status-LED mit Pegelwandler, Testpunkte |
| `ethernet.kicad_sch` | `W5500`, Leitungsabschluss, `RJ45 HanRun HR911105A` |
| `audio.kicad_sch` | `24,576-MHz`-Oszillator, `SRC4382`, `PCM5102A`, Klinke (`PJ-320D`), Toslink (`DLT2180`) |
| `Sendspin.kicad_sym` / `Sendspin.pretty/` | Projekt-Symbole und -Footprints (`ESP32-C5-WROOM-1U`, `DLT2180`) |
| `generator/` | Python-Skripte für Schaltplan, Footprints, 3D-Hüllkörper und Export |

## Prüfstand

- **ERC (`kicad-cli 10.0.8`):** `0` Fehler, `0` Warnungen.
- **DRC (`kicad-cli 10.0.8`, Zonen gefüllt):** `0` Fehler, `0` offene Verbindungen, Schaltplan und Platine synchron. Es verbleiben ausschließlich kosmetische Bestückungsdruck-Warnungen an Platinenkanten/Pads.
- **Bestückdaten:** `50` BOM-Positionen, `121` SMD-Bauteile für die automatische Bestückung (alle mit Teilenummer und überprüfter Rotation). Vier THT-Bauteile werden manuell eingelötet.

Symbol, Footprint und 3D-Modell des `ESP32-C5-WROOM-1U` stammen von Espressif (`espressif/kicad-libraries`, Lizenz CC-BY-SA 4.0 mit Ausnahme für damit erstellte Designs).

## Layout-Eigenschaften

| Eigenschaft | Wert |
|---|---|
| Platinenmaß | `88 × 56 mm`, 4 Lagen, `1,6 mm`, `4 × M3` in den Ecken |
| Lagenaufbau | `F.Cu` Signale + GND · `In1.Cu` durchgehende GND-Ebene · `In2.Cu` Signale + GND · `B.Cu` Signale + GND |
| Bestückung | ausschließlich Oberseite |
| Netzklassen | Default `0,127 / 0,127 mm` · Power `0,4 mm` (`0,15 mm` an Fine-Pitch-Pins), `0,2 mm` Abstand |
| Vias | `0,55 / 0,3` und `0,6 / 0,3 mm`, abgedeckt (tented); `147` GND-Vias |
| Kleinste Strukturen | Bahn `0,095 mm` (kurze Stücke an Fine-Pitch-Pads), Bohrung `0,3 mm` |

- **Links:** Ethernet (`HR911105A`, `W5500`, Quarz), Status-LED (`D3`, `APA106-F5`) mit Pegelwandler (`U12`), Erweiterungsleiste `J4` an der Vorderkante.
- **Mitte:** `USB-C` mit Schutzbeschaltung, Lastschalter und `3,3-V`-Schaltregler; darunter das `ESP32-C5`-Modul (`U.FL`-Anschluss zur Buchsenkante).
- **Rechts:** Audio-Bereich (`DLT2180`, `PJ-320D`, `SRC4382`, `PCM5102A`, `24,576-MHz`-Oszillator), `Reset`-/`Boot`-Taster (`SW1`/`SW2`) an der Vorderkante.

### Signalführung und Entkopplung
- **Schaltregler (`U3`):** Eingangskondensatoren `1,3 / 1,8 mm` an `VIN`; Schaltknoten `BUCK_SW` `2,6 mm` ohne Vias.
- **ESP-Modul (`U6`):** `100 nF` / `22 µF` bei `1,6 / 2,9 mm`.
- **SRC4382 (`U8`):** Je ein `100 nF` bei `1,5–1,6 mm` an Pins `9`, `17`, `33` und `42` (plus `C43` an Modus-Pin `18`/`CPM`).
- **PCM5102A (`U9`), Analog-LDO (`U4`), Oszillator (`X1`):** Entkopplungskondensatoren `1,0–1,8 mm` an den jeweiligen Pins; eigene GND-Vias unter dem DAC (`≤ 1,5 mm`); Analogausgang ausschließlich auf `F.Cu` ohne Vias und ohne benachbarte Digitalleitungen.
- **W5500 (`U7`):** Pin `23` (`RSVD`) an `GND`; `TOCAP`-Kondensator `C32` und `C31` (`1V2O`) jeweils `1,6 mm` ohne Via am Pin.
- **Ethernet- und USB-Leitungen:** `100BASE-TX` und USB Full Speed (`12 MBit/s`) sind elektrisch kurz gegenüber den Anstiegszeiten (`≈ 12 mm` direkt zwischen `W5500` und `J2`); die durchgehende GND-Ebene auf `In1.Cu` sorgt für geschlossene Rückleitungen.

### Drehkorrekturen (Bestückdatei)
In `generator/export_production.py` (`ROT_FIX`) sind folgende Korrekturen je Teilenummer hinterlegt:
- `SOT-23` außer `U1`: `180°`
- `U1` (`USBLC6`) sowie `U7`/`U8`/`U9` (`QFP`/`TSSOP`): `−90°`

### Export-Details (`export_production.py`)
- Positionen mit identischer Teilenummer (`SW1`/`SW2`) werden zu einer BOM-Zeile zusammengefasst.
- CSV-Export erfolgt rein in ASCII (`100R`, `2,2uH`).
- Die vier manuell bestückten THT-Teile (`Montage = selbst löten`) werden getrennt nach `production/tht_manual.csv` geschrieben.

## Manuelle Bestückung und Erweiterungsleiste `J4`

| Teil | Hinweis |
|---|---|
| `J2` `RJ45 HR911105A` | Teilenummer `C12074`; nur für Varianten mit Ethernet |
| `U11` Toslink `DLT2180` | Variante **Transmitting** (`Pin 1 GND` eckiges Pad, `2 Vcc`, `3 Vin`, `2,7–5,5 V`, TTL, `25 Mb/s`); Gesamthöhe inkl. oberer Montagelasche **`19,3 mm`** |
| `J4` Stiftleiste `1×9` | `2,54 mm` Raster, optional |
| `D3` `APA106-F5` (`5 mm`) | `LED_THT:LED_D5.0mm-4_RGB_Staggered_Pins`; Pinfolge auf der Platine: Pad 1 (`DOUT`, eckig), Pad 2 (`GND`), Pad 3 (`+5V`), Pad 4 (`DIN`) |

Pinbelegung `J4` (Vorderkante links, `Pin 1` bei `x = 10,0 mm`, `Pin 9` bei `x = 30,3 mm`):

| Pin | Signal | Funktion |
|---|---|---|
| `1` | `+5V` | hinter PTC und Lastschalter (ca. `0,3 A` Reserve) |
| `2` | `LED DOUT` | Datenausgang von `D3` (`5 V`) für weitere adressierbare LEDs |
| `3` | `GND` | Masse |
| `4` | `GPIO11` (`TXD0`) | frei (Logs laufen über USB; gibt beim Start kurz Bootmeldungen aus) |
| `5` | `GPIO12` (`RXD0`) | frei (geeignet z. B. für IR-Sender) |
| `6` | `GND` | Masse |
| `7` | `+3V3` | Ausgang des `2-A`-Schaltreglers |
| `8` | `SCL` (`GPIO4`) | I²C-Bus mit `SRC4382` (`0x70`, `4,7 kΩ` Pull-ups vorhanden) |
| `9` | `SDA` (`GPIO5`) | I²C-Bus für Sensoren, Displays oder Portexpander |

## Bestückungsvarianten

| Variante | Änderung |
|---|---|
| Line-Pegel `−10 dB` | `R44`/`R45 = 470 Ω` bestücken (Standard: unbestückt) |
| Ohne LAN | `J2` nicht bestücken (`W5500` bleibt auf der Platine, Firmware nutzt WLAN) |
| Ohne Toslink | `U11` nicht bestücken |

## Hinweise zur Spannungsversorgung
Die TVS-Diode `D1` (`SMAJ5.0A`) klemmt Überspannungen erst oberhalb der Grenzspannung (`6 V`) von `U2`/`U3`. Im Betrieb sollte ein geregeltes `5-V`-Markennetzteil (`≥ 1 A`) verwendet werden.

## Gehäuse (siehe [`enclosure/`](../enclosure/README.md))

Koordinaten in mm, Ursprung links oben auf der Platine (`88 × 56 mm`), Steckseite der Buchsen = obere Kante (`y = 0`).

| Öffnung | Lage / Maß | Hinweis |
|---|---|---|
| WLAN-Antenne (`RP-SMA`) | Loch `Ø 6,7 mm` (`1/4"-36 UNS ≈ 6,35 mm`), Wandstärke `2,4 mm` | `U.FL → RP-SMA`-Pigtail (`10 cm`), Lücke zwischen USB-C und Toslink (`x = 45,8 mm`, `z = 8,5 mm`) |
| `USB-C` (`J1`) | Mitte `x = 34,0`, obere Kante | |
| `RJ45` (`J2`) | `x = 9,0 … 25,0`, obere Kante, Höhe ca. `13,5 mm` | nur bei Varianten mit LAN |
| `Toslink` (`U11`, `DLT2180`) | Mitte `x = 57,0`, obere Kante; Gesamthöhe **`19,3 mm`** | oberer Flansch `7,0 × 8,0 mm` ab `2,3 mm` hinter Platinenkante |
| Klinke (`J3`) | Mitte `x = 74,0`, obere Kante | |
| Status-LED (`D3`) | Mitte `4,2 / 44,0` | `Ø 5,3-mm`-Loch im Deckel |
| Taster `Reset`/`Boot` (`SW1`/`SW2`) | `71,0 / 52,0` und `77,0 / 52,0` | optional im Deckel aktivierbar |
| Befestigung | `4 × M3` bei `3,5 / 3,5` · `84,5 / 3,5` · `3,5 / 52,5` · `84,5 / 52,5` | |
| Erweiterung `J4` | `x = 8,7 … 31,6`, untere Kante | optionale Deckel-Variante |

## GPIO-Belegung (`ESP32-C5`)

| GPIO | Modulpin | Signal | Ziel |
|---|---|---|---|
| `0` | `6` | `ETH_INT` | `W5500 INTn` |
| `1` | `7` | `ETH_RST` | `W5500 RSTn` (Pull-up) |
| `2` | `4` | `ETH_MISO` | `W5500 SPI` (Strapping-Pin) |
| `3` | `5` | `LED_DIN` | `74AHCT1G125` → `D3 APA106-F5` (Strapping-Pin) |
| `4 / 5` | `17 / 16` | `I2C_SCL / I2C_SDA` | `SRC4382` (`0x70`), `4,7 kΩ` Pull-up |
| `6 / 7` | `8 / 9` | `ETH_SCLK / ETH_MOSI` | `W5500 SPI` (`GPIO7` Strapping-Pin) |
| `8` | `10` | `SRC_RDY` | `SRC4382 RDY` (Low = eingerastet) |
| `9` | `11` | `DAC_XSMT` | `PCM5102A` Soft-Mute (Low = stumm, Pull-down) |
| `10` | `12` | `ETH_CS` | `W5500 SCSn` |
| `11 / 12` | `25 / 24` | `TXD0 / RXD0` | `TP4`/`TP5` und `J4` (Pin `4/5`) |
| `13 / 14` | `13 / 14` | `USB D− / D+` | `USB-C` (Flashen, Logs) |
| `23 / 24 / 25` | `21 / 23 / 26` | `I2S BCK / LRCK / DOUT` | `SRC4382` Port A (über `33 Ω`) |
| `26` | `27` | `SRC_RST` | `SRC4382 RST` (Pull-up + RC, low-aktiv) |
| `27` | `18` | `SRC_MUTE` | `SRC4382 MUTE` (High = stumm, Pull-up) |
| `28` | `15` | `ESP_BOOT` | Boot-Taster `SW2` |

## Fertigungsdaten neu erzeugen

```powershell
& "$env:LOCALAPPDATA\Programs\KiCad\10.0\bin\python.exe" hardware/generator/export_production.py
```

Änderungen an Schaltplan und Layout sollten direkt in KiCad erfolgen; `export_production.py` erzeugt anschließend `gerber.zip`, `bom.csv`, `cpl.csv` und `tht_manual.csv` neu.
