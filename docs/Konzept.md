# Architektur & Hardware-Konzept – Sendspin-Audioplayer (ESP32-C5, Rev. A)

Technische Übersicht der finalen Architektur (Rev. A): **ESP32-C5-WROOM-1U-N8R8** (Dualband-WLAN 2,4 + 5 GHz), 100-MBit-Ethernet (`W5500`), asynchroner Abtastratenwandler (`TI SRC4382`) mit integriertem S/PDIF-Sender, analoger DAC (`TI PCM5102A`) sowie parallele Ausgabe über `3,5-mm`-Klinke und `Toslink` (`DLT2180`). Versorgung ausschließlich über `USB-C` (`5 V`).

---

## 1. Kernentscheidungen

| Bereich | Lösung | Begründung |
|---|---|---|
| **MCU / WLAN** | `ESP32-C5-WROOM-1U-N8R8` (`U.FL`) | Dualband-WLAN 6 (`2,4 + 5 GHz`), `8 MB` Flash, `8 MB` Quad-PSRAM, RISC-V `240 MHz` |
| **Ethernet** | `WIZnet W5500` + `HR911105A` | `100BASE-TX` über SPI (`25 MHz`) mit Interrupt- und Reset-Leitung |
| **Takt / S/PDIF** | `TI SRC4382` + `24,576-MHz`-Oszillator | Entkoppelt beide Audioausgänge vollständig vom ESP-Takt (ASRC) und integriert den S/PDIF-Sender |
| **Analog-DAC** | `TI PCM5102A` | `112 dB` Dynamik, `2,1 Vrms` massebezogen ohne Koppelkondensatoren, Hardware-Soft-Mute (`XSMT`) |
| **Toslink** | `DLT2180` (*Transmitting*) | Optischer Sender mit integriertem Treiber (`2,7–5,5 V`, TTL, `25 Mb/s`, JIS F05) |
| **Lautstärke** | `SRC4382` (`audio_dac`-Plattform) | `0,5-dB`-Schritte linear in dB (`−49 … 0 dB`) mit TPDF-Dither direkt im SRC |
| **Versorgung** | `USB-C` (`5 V`) | CC1/CC2 je `5,1 kΩ`, PTC (`0,75 A`), TVS (`SMAJ5.0A`), ESD (`USBLC6-2SC6`), Lastschalter (`TPS22918`) mit Sanftanlauf |
| **Masseführung** | Durchgehende GND-Ebene (`In1`) | Zonenprinzip statt geschlitzter Masseflächen für definierte Rückstrompfade |
| **Software** | ESPHome `≥ 2026.11` / Music Assistant `≥ 2.11.0b4` | Sendspin `1.0.0-rc1`, ESP-IDF-Framework |

---

## 2. Blockschaltbild

```text
                     ┌──────────────────────── Stromversorgung ────────────────────────┐
 USB-C (5,1k CC1/CC2) ─ PTC ─ TVS ─ TPS22918 (Sanftanlauf) ─ 5V ─┬─ TLV62569 (Buck) ── 3V3_D ──┬─ XC6206 ── 1V8 (SRC-Kern)
                                                                  │                             └─ ESP32-C5, W5500, SRC-I/O, Toslink
                                                                  ├─ Ferrit ─ TPS7A2033 (LDO) ── 3V3_A ── PCM5102A, Oszillator
                                                                  └─ 74AHCT1G125 ── APA106-F5 (Status-LED)

                     ┌──────────────────────────── Audio ─────────────────────────────┐
 ESP32-C5 ── I2S (BCK/LRCK/DATA, 48 kHz, Master) ──► SRC4382 Port A (Slave)
                                                         │ ASRC (128 dB)
 24,576-MHz-Oszillator ──┬── MCLK ──────────────────────► SRC4382
                         │                               ├─ Port B (Master, 48 kHz) ──► PCM5102A ──► RC ──► 3,5-mm-Klinke
                         └── SCK ─────────────────────────────────────────────────────►┘
                                                         └─ DIT (S/PDIF) ── AESOUT ──► 74LVC1G04 ──► DLT2180 (Toslink)

 ESP32-C5 ── SPI ──► W5500 ──► RJ45 HanRun HR911105A (Übertrager + LEDs)
 ESP32-C5 ── I2C ──► SRC4382 (Konfiguration)   ·   GPIO ──► SRC-MUTE, DAC-XSMT, RGB-LED
 ESP32-C5-WROOM-1U ── U.FL ──► Pigtail ──► RP-SMA an der Gehäusewand (Dualband-Antenne 2,4/5 GHz)
```

---

## 3. Audio-Kette

### 3.1 Asynchroner Abtastratenwandler (`TI SRC4382`)
Der `ESP32-C5` besitzt keine dedizierte Audio-PLL; sein I²S-Takt weist fraktionierten Jitter auf. Der `SRC4382` trennt Quell- und Ausgangstakt vollständig:

- **Port A (Slave):** empfängt I²S (`48 kHz`, `24 Bit`) vom `ESP32-C5`.
- **ASRC:** `128 dB` Dynamik, `−125 dB` THD+N, überführt die Daten in die Taktdomäne des lokalen `24,576-MHz`-Oszillators (`512 × 48 kHz`).
- **Port B (Master):** erzeugt sauberes `BCK`/`LRCK` für den `PCM5102A`.
- **DIT (`AESOUT`):** erzeugt normgerechtes `S/PDIF` (`48 kHz`, Consumer, PCM, `24 Bit`, Copy permitted).
- **Gruppenlaufzeit:** konstant ca. `102,5 / f_S ≈ 2,1 ms` bei `48 kHz` (in ESPHome über `fixed_delay: "2200us"` kompensiert).
- **Reset-Unabhängigkeit:** `RST` liegt nicht an `EN` des ESP, sondern an `GPIO26` mit Pull-up und Power-on-RC. Bei einem ESP-Neustart oder OTA-Update laufen Oszillator und `SRC4382` unterbrechungsfrei weiter.
- **Alternative:** `SRC4392IPFBR` (`C2860057`) ist pin- und registerkompatibel.

### 3.2 Analogausgang (`TI PCM5102A`)
- `112 dB` Dynamik, `−93 dB` THD+N, `2,1 Vrms` massebezogen über interne Ladungspumpe.
- Betrieb als Slave mit `SCK = 24,576 MHz` vom Oszillator (interne PLL inaktiv).
- Hardware-Modus: `FMT = I2S`, `FLT = Normal Latency`, `DEMP = Off`.
- `XSMT` (Soft-Mute) mit Pull-down an `GPIO9`: Ausgang bleibt beim Booten und bei Reset stumm.
- Ausgangsfilter: `1 kΩ / 1 nF C0G` (`159 kHz`). Unbestückte Querwiderstände `R44`/`R45` (`470 Ω`) ermöglichen optional einen `−10-dB`-Spannungsteiler.

### 3.3 S/PDIF / Toslink (`DLT2180`)
- Speisung aus `AESOUT` über `74LVC1G04` (`U10`) mit Peaking-Netzwerk (`120 Ω ∥ 47 pF + 100 Ω`) an `DLT2180` (`U11`).
- Klinke und Toslink erhalten denselben Datenstrom und arbeiten parallel und sample-genau synchron.

### 3.4 Lautstärke & Pegel
- **dB-lineare Kennlinie:** `0 … 100 %` entspricht `−49 … 0 dB` (`0,5-dB`-Schritte im `SRC4382`).
- **Pegelbegrenzung im Gerät:** `volume_max` (z. B. `70 %`) wird in ESPHome konfiguriert, sodass der Regler in Music Assistant über den gesamten Bereich (`0 … 100 %`) nutzbar bleibt.
- **Störabstand:** Selbst bei `−15 dB` digitaler Dämpfung verbleiben ca. `97 dB` Dynamik.

### 3.5 Plopp- und Knackfreiheit
- Beim Einschalten halten `XSMT` (Pull-down) und `SRC-MUTE` (Pull-up) beide Ausgänge stumm, bis der `SRC4382` vollständig konfiguriert und eingerastet (`RDY = Low`) ist.
- Der I²S-Bus bleibt dauerhaft aktiv (`timeout: never`); bei Pause/Stille laufen Null-Samples weiter.
- Vor einem Neustart oder OTA-Update schaltet `on_shutdown` beide Ausgänge aktiv weich stumm.

---

## 4. Netzwerk

- **Ethernet:** `WIZnet W5500` (`SPI 25 MHz`, `25-MHz`-Quarz) an `RJ45 HanRun HR911105A` (getrennte `TCT`/`RCT`-Mittenanzapfungen, interner Bob-Smith-Abschluss, integrierte Link-/Activity-LEDs). Schirm über `1 nF / 2 kV ∥ 1 MΩ` an `GND`.
- **WLAN:** `ESP32-C5-WROOM-1U` mit `U.FL → RP-SMA`-Pigtail (`10 cm`) und externer Dualband-Rundstrahlantenne (`2,4 + 5 GHz`, `2–3 dBi`). `power_save_mode: none` für unterbrechungsfreies Streaming.
- **Verbindungslogik:** `network: priority: [ethernet, wifi]`. In [`firmware/sendspin-platine-dashboard.yaml`](../firmware/sendspin-platine-dashboard.yaml) startet WLAN mit `enable_on_boot: false` und wird ausschließlich aktiviert, wenn nach `10 s` kein Ethernet-Link besteht; beim Einstecken von Ethernet wird WLAN sofort deaktiviert (`wifi.disable:`), sodass der Player stets eindeutig im Netzwerk erscheint.

---

## 5. Stromversorgung & Leistungsbudget

### 5.1 Eingangsschutz (`USB-C`)
- 16-Pin-Buchse (`TYPE-C-31-M-12`), je `5,1 kΩ` getrennt an `CC1` und `CC2`.
- ESD-Schutz (`USBLC6-2SC6`), selbstrückstellende Sicherung (`PTC 0,75 A`), TVS-Diode (`SMAJ5.0A`), Lastschalter (`TPS22918`, `CT = 1 nF` → Sanftanlauf ca. `2,5 ms`). Vor dem Schalter liegen nur `1 µF` Kapazität.
- Dieselbe USB-C-Buchse dient zum initialen Flashen und für USB-Serial-JTAG-Logs.

### 5.2 Spannungsregler
- **`+3V3` (digital):** `TI TLV62569` (Buck, `2 A`, `150 kΩ / 33 kΩ + 22 pF` → `3,33 V`).
- **`+3.3VA` (analog):** `TI TPS7A2033` (rauscharmer LDO, ca. `7 µVrms`) über Ferrit aus `+5V`, ausschließlich für `PCM5102A` und Oszillator.
- **`+1V8`:** `XC6206P182` aus `+3V3` für den `SRC4382`-Kern.

### 5.3 Geschätztes Leistungsbudget (`3,3 V`)

| Verbraucher | typ. | Spitze |
|---|---|---|
| `ESP32-C5` (WLAN aktiv) | `120 mA` | `350 mA` |
| `W5500` (`100 MBit` Link) | `130 mA` | `140 mA` |
| `SRC4382` (DIR aus) + `1V8` | `50 mA` | `70 mA` |
| `PCM5102A`, Oszillator, Toslink, LED | `50 mA` | `60 mA` |
| **Summe (`3,3 V`)** | **`≈ 350 mA`** | **`≈ 600 mA`** |

Am `5-V`-Eingang ergibt das ca. `260 mA` typisch (`≈ 450 mA` Spitze); bei deaktiviertem WLAN (LAN-Betrieb) ca. `200 mA` typisch. Ein geregeltes `5-V`-Markennetzteil (`≥ 1 A`) genügt.

---

## 6. Platine & Mechanik

- **Abmessungen:** `88 × 56 × 1,6 mm`, 4 Lagen, einseitig auf der Oberseite bestückt, `4 × M3`-Befestigungslöcher.
- **Lagenaufbau:** `F.Cu` Signale + GND · `In1.Cu` durchgehende GND-Ebene · `In2.Cu` Signale + GND · `B.Cu` Signale + GND.
- **Zonenprinzip:** Digital-/HF-Bereich (ESP-Modul, `W5500`, Buck, USB) räumlich getrennt vom Audio-Bereich (Oszillator, `SRC4382`, `PCM5102A`, Analog-LDO, Klinke, Toslink).
- **Anschlüsse:** Alle Buchsen (`RJ45`, `USB-C`, `Toslink`, `3,5-mm`-Klinke) liegen bündig an einer Kante; das `U.FL`-Steckgesicht zeigt zur selben Kante.
- **Bedienung / Anzeige:** `5-mm`-RGB-LED `APA106-F5` (`D3`, `5 V` über `74AHCT1G125` + `33 Ω`), `Reset`/`Boot`-Taster (`SW1`/`SW2`), Erweiterungsleiste `J4` (`1×9`, `2,54 mm`, `+5V`, `LED DOUT`, `GND`, `GPIO11/12`, `GND`, `+3V3`, `SCL`, `SDA`).
- **Gehäuse:** Parametrisches, werkzeuglos öffnendes 3D-Druck-Gehäuse in [`enclosure/`](../enclosure/README.md).

---

## 7. Firmware-Architektur

- **Plattform:** ESPHome `≥ 2026.11`, ESP-IDF, `esp32c5`, `8 MB` Flash, Quad-PSRAM `80 MHz`.
- **Audiokette:** `sendspin` → `media_source: sendspin` (`48 kHz`, `24 Bit`, FLAC bevorzugt, PCM als Rückfall) → `speaker_source` → `i2s_audio` (`48 kHz`, `32-Bit`-Slots, `timeout: never`).
- **`api: reboot_timeout: 0s`** und **`wifi: reboot_timeout: 0s`**: Verhindert ungewollte Neustarts ohne verbundenen API-Client oder bei reinem LAN-Betrieb. Ein eigener Watchdog startet erst nach `15 min` ohne jede Netzwerkverbindung neu.
- **`SRC4382`-Treiber:** External Component [`firmware/components/src4382`](../firmware/components/src4382/README.md) (I²C `0x70`, Warmstart ohne Taktunterbrechung, `10-s`-Gesundheitsprüfung über Register `0x03`; Register `0x01` wird ausschließlich beschrieben).

---

## 8. Hauptbauteile

Die vollständige Stückliste befindet sich in [`hardware/production/bom.csv`](../hardware/production/bom.csv), die manuell zu bestückenden Teile in [`hardware/production/tht_manual.csv`](../hardware/production/tht_manual.csv).

| Funktion | Bauteil | Teilenummer | Bestückung |
|---|---|---|---|
| MCU + WLAN | `ESP32-C5-WROOM-1U-N8R8` | `C54951858` | SMD (Alternative `N16R8`: `C54951857`) |
| Ethernet | `WIZnet W5500` | `C32843` | SMD |
| Quarz `W5500` | `X322525MOB4SI` (`25 MHz`) | `C9006` | SMD |
| RJ45 + Übertrager | `HanRun HR911105A` | `C12074` | THT (manuell) |
| ASRC + S/PDIF | `TI SRC4382IPFBR` | `C2651244` | SMD (Alternative `SRC4392`: `C2860057`) |
| Audio-Oszillator | `Abracon ASV-24.576MHZ-EJ-T` | `C1988904` | SMD |
| DAC | `TI PCM5102APWR` | `C107671` | SMD |
| Toslink-Sender | `DLT2180` (*Transmitting*) | – | THT (manuell) |
| Buck `3,3 V` | `TI TLV62569DBVR` | `C141836` | SMD |
| LDO analog `3,3 V` | `TI TPS7A2033PDBVR` | `C2862740` | SMD |
| LDO `1,8 V` | `XC6206P182MR` | `C347373` | SMD |
| USB-C-Buchse | `TYPE-C-31-M-12` (16 Pin) | `C165948` | SMD |
| USB-ESD | `USBLC6-2SC6` | `C2827654` | SMD |
| USB-TVS | `SMAJ5.0A` | `C2925443` | SMD |
| USB-Lastschalter | `TI TPS22918DBVR` | `C131941` | SMD |
| Klinke `3,5 mm` | `PJ-320D` | `C431535` | SMD |
| Status-LED | `APA106-F5` (`5 mm`) | – | THT (manuell) |
| LED-Pegelwandler | `SN74AHCT1G125DBVR` | `C7484` | SMD |
| Toslink-Treiber | `SN74LVC1G04DBVR` | `C434067` | SMD |

---

## Quellen

- ESPHome-Dokumentation: [Sendspin](https://esphome.io/components/sendspin/) ·
  [Sendspin Media Source](https://esphome.io/components/media_source/sendspin/) ·
  [Speaker Source Media Player](https://esphome.io/components/media_player/speaker_source/) ·
  [Network](https://esphome.io/components/network/) ·
  [Ethernet](https://esphome.io/components/ethernet/) ·
  [I²S Speaker](https://esphome.io/components/speaker/i2s_audio/)
- TI-Datenblätter: [SRC4382](https://www.ti.com/lit/ds/symlink/src4382.pdf) · [PCM5102A](https://www.ti.com/lit/ds/symlink/pcm5102a.pdf)
