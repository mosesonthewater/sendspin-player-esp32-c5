# Sendspin-Audioplayer (ESP32-C5)

Kompakte Audioplayer-Platine für **ESPHome** und **Sendspin** (Music Assistant) auf Basis des **ESP32-C5-WROOM-1U**: Dualband-WLAN (2,4 + 5 GHz, externer Antennenanschluss), 100-MBit-Ethernet (`W5500`), asynchroner Abtastratenwandler (`TI SRC4382`) mit integriertem S/PDIF-Sender sowie paralleler Analog- und Digitalausgabe (`3,5 mm` Klinke + `Toslink`). Stromversorgung über USB-C.

![Sendspin-Audioplayer ESP32-C5 im 3D-gedruckten Gehäuse](fotos/hero_assembled.jpg)

| Rückseite (Anschlüsse) | Geöffnetes Gehäuse & Deckel | Bestückte Platine |
|---|---|---|
| ![Anschlüsse](fotos/ports_rear.jpg) | ![Geöffnet](fotos/inside_and_lid.jpg) | ![Platine](fotos/pcb_installed.jpg) |

## Übersicht

- **[docs/Konzept.md](docs/Konzept.md)** – Architektur, Bauteilwahl, Audiokonzept und technische Entscheidungen
- **[hardware/](hardware/README.md)** – KiCad-10-Schaltplan und Layout Rev. A (`88 × 56 mm`, 4 Lagen), Fertigungsdaten (`hardware/production/`), 3D-Ansichten und GPIO-Belegung
- **[enclosure/](enclosure/README.md)** – Parametrisches, stützfreies 3D-Druck-Gehäuse (`build_enclosure.py`, druckfertige STLs) inkl. LED-Löt-Abstandslehre
- **[firmware/](firmware/)** – ESPHome-Konfigurationen und eigene Komponente **[`components/src4382`](firmware/components/src4382/README.md)** (I²C-Initialisierung, Lautstärke und Mute des SRC4382)

| Datei | Zweck |
|---|---|
| [`firmware/sendspin-package.yaml`](firmware/sendspin-package.yaml) | Gemeinsames ESPHome-Paket für direkten GitHub-Import (`packages:` + `src4382` via `git`) |
| [`firmware/sendspin-platine-dashboard.yaml`](firmware/sendspin-platine-dashboard.yaml) | Eigenständige Konfiguration für das ESPHome-Dashboard (LAN-exklusiver Betrieb mit WLAN-Fallback, Status-/Störungs-LED, `Restart`-Button) |
| [`firmware/sendspin-platine.yaml`](firmware/sendspin-platine.yaml) | Eigenständige Konfiguration mit `secrets.yaml` |
| [`firmware/sendspin-basis-test.yaml`](firmware/sendspin-basis-test.yaml) | Inbetriebnahme-Test ohne Audio (Netzwerk, LED, BOOT-Taster, I²C-Scan auf `0x70`) |
| [`firmware/sendspin-c5-wlan-test.yaml`](firmware/sendspin-c5-wlan-test.yaml) | Dualband-WLAN-Test für ein `ESP32-C5-DevKitC-1` |

**Voraussetzungen:** ESPHome ≥ `2026.11`, Music Assistant ≥ `2.11.0b4` (Sendspin `1.0.0-rc1`).

## Hardware-Aufbau (Rev. A)

Die SMD-Bauteile sind einseitig auf der Oberseite platziert (geeignet für automatisierte SMD-Bestückung). Vier bedrahtete Bauteile werden nachträglich von oben bestückt (siehe auch [hardware/README.md](hardware/README.md)):

| Schritt | Bauteil | Hinweis |
|---|---|---|
| 0 | Vorprüfung | Sichtprüfung; `TP1` (`+5V`) und `TP2` (`+3V3`) gegen `TP3` (`GND`) auf Kurzschluss prüfen; Spannungen über USB-C messen (`TP1 ≈ 5 V`, `TP2 ≈ 3,3 V`, `TP6 ≈ 3,3 V`, `TP7 ≈ 1,8 V`) |
| 1 | `J4` Stiftleiste `1×9` | Optional; erst Pin 1 ausrichten, dann Pin 9, dann die übrigen Pins (`Pin 3/6 = GND` mit mehr Wärme) |
| 2 | `U11` `DLT2180` (Toslink) | Vorab testen (`Pin 1 GND`, `Pin 2/3` an `3,3 V` → optischer Ausgang leuchtet rot); Vorderkante bündig mit Platinenkante; Gesamthöhe mit oberer Montage-Lasche: `19,3 mm` |
| 3 | `J2` RJ45 (`HR911105A`) | Nur für Varianten mit Ethernet; erst Signal-Pins, zuletzt die Schirmlaschen |
| 4 | `D3` `APA106-F5` (`5 mm`) | Max. ca. `3 s` pro Pin; für das Gehäuse auf einheitliche Höhe löten (`17,5 mm` empfohlen für den `17,8-mm`-Deckel; [Löt-Abstandslehre](enclosure/README.md)) |

**Pinbelegung `APA106-F5` bei Bauformen ohne abgeflachte Seite:** Pinfolge `DIN – +5V – GND – DOUT`. Das längste Bein (`GND`) ist das zweite von einem Ende und gehört in **Pad 2**; das benachbarte äußere Bein (`DOUT`) gehört in das **eckige Pad 1**. Auf der Platine liegen die Bohrungen von der RJ45-Seite zur Vorderkante in Zickzack-Anordnung: Pad 1 (`DOUT`, eckig), Pad 2 (`GND`), Pad 3 (`+5V`), Pad 4 (`DIN`).

## Inbetriebnahme (Firmware)

### Schnellstart direkt über GitHub (`packages:`, empfohlen)
Kein lokales Kopieren von `components/src4382/` oder Basis-Dateien erforderlich – jede Geräte-YAML im ESPHome-Dashboard braucht nur folgende Zeilen:

```yaml
substitutions:
  name: sendspin-raumname          # anpassen (nur Kleinbuchstaben, Ziffern und Bindestriche)
  friendly_name: Sendspin Raumname
  volume_max: "70%"
  volume_initial: "30%"
  # fixed_delay: "2200us"        # optional

packages:
  sendspin:
    url: https://github.com/mosesonthewater/sendspin-player-esp32-c5
    ref: main
    refresh: 0s
    files:
      - firmware/sendspin-package.yaml

api:
  encryption:
    key: !secret sendspin_api_key
  reboot_timeout: 0s

ota:
  - platform: esphome
    password: !secret sendspin_ota_password
```

*(Änderungen im GitHub-Repository werden beim nächsten **Install / Update** im Dashboard automatisch übernommen. `wifi_ssid`, `wifi_password`, `sendspin_api_key` und `sendspin_ota_password` bleiben lokal in `secrets.yaml`.)*

### Manuell (lokal)
1. **Stufe 1 (Basis-Test):** Neues ESP32-C5-Gerät im ESPHome-Dashboard anlegen, [`firmware/sendspin-basis-test.yaml`](firmware/sendspin-basis-test.yaml) übernehmen (`api`-Schlüssel und `ota`-Passwort eintragen) und initial über USB flashen. Im Log prüfen, dass der I²C-Scan den SRC4382 unter **`0x70`** findet.
2. **Stufe 2 (Audio):** Ordner `firmware/components/src4382` in das Konfigurationsverzeichnis des Dashboards unter `components/src4382/` kopieren, [`firmware/sendspin-platine-dashboard.yaml`](firmware/sendspin-platine-dashboard.yaml) übernehmen und per OTA installieren. Nach Änderungen an der Komponente die Dateien erneut kopieren.

> **Hinweis zu `network`:** Bei eingestecktem Ethernet-Kabel deaktiviert die Dashboard-Konfiguration WLAN automatisch (`enable_on_boot: false` + `ethernet: on_connect/on_disconnect`), sodass das Gerät nur einmal in Music Assistant erscheint. Wird das Kabel entfernt, schaltet sich WLAN nach `10 s` automatisch als Rückfall zu.

## Hardware-Verifikation (Rev. A)

| Bereich | Status |
|---|---|
| Spannungen | `TP2 ≈ 3,29 V`, `TP7 ≈ 1,78 V` (unter Last stabil) |
| MCU / Speicher | ESP32-C5 rev 1.2, `8 MB` PSRAM erkannt |
| WLAN | 2,4 GHz und 5 GHz verbunden (`band_mode: AUTO`) |
| I²C / SRC4382 | Adresse `0x70` erkannt, Konfiguration erfolgreich |
| Audio | Ausgabe über Klinke und Toslink bestätigt |
| Status-LED | `APA106-F5` funktionsfähig (bei vertauschtem Rot/Grün `channel_colors: GRB` setzen) |

### Bekanntes Verhalten des SRC4382: Lesen von Register `0x01` setzt den Chip zurück

Bei der Hardware-Inbetriebnahme zeigte sich ein **nicht im TI-Datenblatt (`SBFS030C`) dokumentiertes Verhalten**:

- **Symptom:** Register `0x01` (Power-Control) liest sich stets als `0x00`, und **jeder Lesezugriff auf Adresse `0x01` setzt den gesamten SRC4382 zurück** (alle Register auf Default, alle Blöcke aus).
- **Verifikation:** Alle übrigen Register (`0x03 … 0x30`) lassen sich korrekt schreiben und zurücklesen. Wird `0x01` nur geschrieben und anschließend `0x03` gelesen, bleibt die Konfiguration vollständig erhalten; erst ein nachfolgender Lesezugriff auf `0x01` löscht sämtliche Einstellungen.
- **Lösung in `firmware/components/src4382`:** Register `0x01` wird ausschließlich beschrieben und nie gelesen. Die zyklische Gesundheitsprüfung (alle `10 s`) erfolgt über Register `0x03`; die Warmstart-Prüfung nutzt `0x03`/`0x05`/`0x07`; beim Rücklesen des Kanalstatus (Seite 2) wird Adresse `0x01` ausgelassen.

## Status-LED (Farb- & Blinkcodes)

Die Status-LED (`D3`, `APA106-F5`) zeigt nach dem Einschalten **15 Minuten** lang den Betriebszustand an und schaltet sich anschließend im Normalbetrieb ab. Bei einer anhaltenden Netzwerkstörung (`> 60 s` ohne LAN und WLAN) blinkt sie auch danach wieder **orange**, bis die Verbindung zurückkehrt (über den Schalter `Status-LED Anzeige (15 min + Störung)` abschaltbar).

| Farbe / Muster | Bedeutung |
|---|---|
| **Weiß** (kurz beim Start) | Lebenszeichen beim Booten |
| **Orange blinkend** (`1 s` an / `1 s` aus) | Kein Netzwerk (sucht LAN/WLAN bzw. Störung `> 60 s`) |
| **Blau** dauerhaft | Verbunden über **LAN**, bereit |
| **Cyan** dauerhaft | Verbunden über **WLAN 5 GHz**, bereit |
| **Magenta** dauerhaft | Verbunden über **WLAN 2,4 GHz**, bereit |
| **Grün** dauerhaft | **Wiedergabe läuft** (Klinke + Toslink, `DAC aktiv`) |
| **Türkis** dauerhaft | **Wiedergabe läuft** (nur Toslink, `DAC` stumm) |
| **Rot blinkend** (`1 s` an / `1 s` aus) | **Stummgeschaltet (`Mute`)** |
| **Aus** (nach `15 min`) | Normalbetrieb mit aktiver Netzwerkverbindung |

## Konfigurationstipps

- **`fixed_delay` (`2200us`):** Kompensiert die Gruppenlaufzeit des `SRC4382` (`≈ 2,1 ms`) und des DAC-Filters; bei Bedarf im Multiroom-Betrieb über `static_delay_adjustable: true` in Music Assistant feinabgleichen.
- **Status-LED (`channel_colors`):** Je nach Charge der `APA106-F5` kann `RGB` oder `GRB` erforderlich sein (leuchtet **Wiedergabe** rot statt grün, auf `GRB` umstellen).
- **`post_connect_roaming`:** In sehr dichten WLAN-Umgebungen mit AP-Wechsel kann `post_connect_roaming: false` die Verbindung beruhigen.

## Hinweise

Open-Source-Hardware-Projekt – Nachbau und Verwendung erfolgen auf eigene Gefahr. Bei der Spannungsversorgung über USB-C sollte ein geregeltes `5 V`-Markennetzteil (`≥ 1 A`) verwendet werden (siehe Hinweise zu USB-Überspannung in [hardware/README.md](hardware/README.md)).

## Lizenz

- **Firmware, Quellcode und Skripte:** [MIT License](LICENSE)
- **Hardware, Schaltpläne, 3D-Gehäuse, Fotos und Dokumentation:** [CC BY-SA 4.0](LICENSE)
