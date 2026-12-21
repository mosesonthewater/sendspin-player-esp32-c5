# External Component `src4382`

Richtet den TI SRC4382 der Sendspin-Platine über I2C ein und übernimmt Lautstärke und Mute.
Eingebunden als `audio_dac`-Plattform; der I2S-Lautsprecher verweist mit `audio_dac: src` darauf.

```yaml
external_components:
  - source: { type: local, path: components }
    components: [src4382]

audio_dac:
  - platform: src4382
    id: src
    address: 0x70          # A0 = A1 = GND
    reset_pin: GPIO26      # RST, low-aktiv
    mute_pin: GPIO27       # MUTE, high = stumm
    ready_pin: GPIO8       # RDY, low = eingerastet
    volume_min: -49dB      # Lautstärke 0 % (100 % = volume_max)
    volume_max: 0dB
    update_interval: 10s   # Gesundheitsprüfung
```

## Was die Komponente tut

| Wann | Verhalten |
|---|---|
| Kaltstart (SRC noch nicht eingerichtet) | Reset-Impuls über RST, dann alle Register setzen, Kanalstatus schreiben, Blöcke einschalten |
| Warmer Start (nur der ESP startet neu, OTA) | SRC läuft weiter, Register werden nur verglichen: keine Unterbrechung der Takte zum DAC |
| Bis der SRC auf den I2S-Strom eingerastet ist | MUTE high (Klinke und Toslink stumm); 50 ms nach RDY = low wird der Ausgang frei |
| SRC verliert die Rastung | sofort MUTE high, Logeintrag (meist hat der Lautsprecher I2S angehalten; keine Warnung) |
| I2S läuft > 1 s, aber kein Einrasten | Warnung im Log und am Gerätestatus |
| Alle 10 s | Merker-Register 0x03 prüfen; antwortet der Chip nicht oder hat er seine Einstellungen verloren: Reset und neu einrichten. Nicht übernommene Lautstärke/Mute nachholen |
| Herunterfahren / OTA | sofort MUTE high (Soft-Mute-Rampe des SRC) |
| Lautstärke / Mute vom Lautsprecher | Dämpfung im SRC (Register 0x30, 0,5-dB-Schritte, linear in dB) und Soft-Mute (Register 0x2D) |
| Mute-Befehl kommt per I2C nicht an | MUTE-Pin hält den Ausgang stumm, bis der Wert nachgeholt ist |

Jeder Schreibzugriff wird zurückgelesen, bei Abweichung ein zweites Mal geschrieben. Ein I2C-Fehler oder ein Wert,
der sich auch dann anders zurückliest, lässt die Einrichtung scheitern: Der Ausgang bleibt stumm, das Log nennt
das Register, und `update()` richtet alle 10 s neu ein. Ausnahme Kanalstatus (betrifft nur Toslink): Während
er geschrieben und zurückgelesen wird, sind Pufferübernahme und AESOUT gesperrt (Register 0x08, TXBTD + AESOFF);
erst das bestätigte Steuerregister gibt Toslink frei. Weicht er nach zwei Schreibversuchen noch ab, bleibt
AESOUT aus. Toslink bleibt dann dunkel statt falsche Metadaten zu senden, die Klinke spielt weiter, und
`update()` versucht es alle 10 s erneut, ebenso wenn der letzte Zugriff auf das Steuerregister scheitert.

## Registerwerte (Datenblatt SBFS030C)

| Register | Wert | Bedeutung |
|---|---|---|
| 0x03 Port A 1 | 0x41 | Slave, 24 Bit I2S; SDOUTA (unbenutzt) stumm |
| 0x04 Port A 2 | 0x00 | – (Slave) |
| 0x05 Port B 1 | 0x39 | Daten vom SRC, Master, 24 Bit I2S → PCM5102A |
| 0x06 Port B 2 | 0x03 | Takt MCLK / 512 = 48 kHz, BCK = 64 fs |
| 0x07 Sender 1 | 0x7C | Takt MCLK / 512, Daten vom SRC, Blockstart intern (BLS als Ausgang), V = 0 |
| 0x08 Sender 2 | 0x01 | AESOUT an (zum Toslink-Treiber), Leitungstreiber TX± aus |
| 0x09 Sender 3 | 0x01 | Kanalstatus vom Host |
| 0x2D SRC 1 | 0x40 / 0x50 | Eingang Port A, Referenz MCLK, rechte Dämpfung folgt der linken; 0x50 = Soft-Mute |
| 0x2E SRC 2 | 0x00 | Dezimationsfilter, keine Deemphasis, Gruppenlaufzeit 64 Samples |
| 0x2F SRC 3 | 0x00 | 24 Bit Ausgang (TPDF-Dither bei Kürzung) |
| 0x30 Dämpfung | 0 … 255 | 0,5 dB pro Schritt |
| 0x01 Power | 0x3D | alles an außer dem S/PDIF-Empfänger. **Nur schreiben, nie lesen** (siehe unten) |

Kanalstatus (Seite 2, beide Kanäle): Consumer, PCM, Kopieren erlaubt, Kategorie allgemein, Kanalnummer 1/2,
48 kHz, Wortbreite 24 Bit. Im Register liegt Bit 0 des Kanalstatus-Bytes im MSB.

**Register 0x01 wird nie gelesen.** Auf realer Hardware liest sich `0x01` stets als `0x00`, und jeder Lesezugriff auf Adresse `0x01` setzt den Chip vollständig zurück (alle Register auf Grundwert, Blöcke aus). Das Schreiben dagegen wirkt normal. Die Komponente schreibt `0x01` deshalb ohne Rücklesen, nutzt `0x03` (Port A) als Merker für „Einstellungen stehen noch“ (Port A/B und Sender 1 für den warmen Start) und lässt beim Rücklesen des Kanalstatus die Adresse `0x01` auf Seite 2 aus.

Das Registeradressbyte trägt im MSB das Auto-Inkrement-Bit; die Komponente greift immer auf genau ein Register
zu und lässt es auf 0.

## Stand

- Kompilierung mit ESPHome `2026.11+` / ESP-IDF `5.5` für `ESP32-C5` ohne Warnungen in `src4382.cpp`.
- Hardware-Verifikation erfolgt: I²C-Konfiguration, Warmstart-Erkennung, Rückleseprüfung (mit Ausnahme von `0x01`), Kanalstatus-Sperre bei Fehlern und Audioausgabe über Klinke und Toslink.
- Hinweis für Windows-Builds: Aufgrund der Pfadlängenbegrenzung empfiehlt sich ein kurzer Build-Pfad (z. B. über `ESPHOME_ESP_IDF_PREFIX` und `esphome: build_path:`) sowie der Start aus PowerShell statt Git-Bash/MSYS.
