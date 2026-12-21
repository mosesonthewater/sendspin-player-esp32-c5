#include "src4382.h"

#include "esphome/core/helpers.h"
#include "esphome/core/log.h"

#include <algorithm>
#include <cmath>

namespace esphome::src4382 {

ESPHOME_LOG_TAG(TAG, "src4382");

// Quelle: TI SBFS030C (SRC4382), Tabelle 3 und Registerbeschreibungen. Registeradressbyte = 7-Bit-Adresse,
// MSB (INC, Auto-Inkrement) bleibt 0: Es wird immer genau ein Register pro Zugriff geschrieben bzw. gelesen.

// --- Registerseite 0 ---
// 0x01 wird nur geschrieben. Auf realer Hardware liest sich 0x01 stets als 0x00, und jeder
// Lesezugriff auf Adresse 0x01 setzt den Chip zurück (alle Register auf Grundwert, Blöcke aus). Deshalb gilt
// 0x03 (Port A) als Merker, ob die Einstellungen noch stehen; Adresse 0x01 wird auf keiner Seite gelesen.
static constexpr uint8_t REG_POWER_RESET = 0x01;
static constexpr uint8_t REG_PORT_A_CTRL1 = 0x03;
static constexpr uint8_t REG_PORT_A_CTRL2 = 0x04;
static constexpr uint8_t REG_PORT_B_CTRL1 = 0x05;
static constexpr uint8_t REG_PORT_B_CTRL2 = 0x06;
static constexpr uint8_t REG_TX_CTRL1 = 0x07;
static constexpr uint8_t REG_TX_CTRL2 = 0x08;
static constexpr uint8_t REG_TX_CTRL3 = 0x09;
static constexpr uint8_t REG_SRC_CTRL1 = 0x2D;
static constexpr uint8_t REG_SRC_CTRL2 = 0x2E;
static constexpr uint8_t REG_SRC_CTRL3 = 0x2F;
static constexpr uint8_t REG_SRC_ATT_L = 0x30;
static constexpr uint8_t REG_PAGE = 0x7F;  // auf jeder Seite vorhanden

// 0x01: RESET | 0 | PDALL | PDPA | PDPB | PDTX | PDRX | PDSRC  (PDxx = 1 heißt: Block läuft)
// Alle Blöcke an, nur der S/PDIF-Empfänger (DIR) bleibt aus.
static constexpr uint8_t POWER_ON = 0x3D;
// 0x03: 0 | AMUTE | AOUTS[1:0] | AM/S | AFMT[2:0]
// Port A: Slave, 24 Bit I2S (AFMT = 001). SDOUTA ist nicht angeschlossen und bleibt low (AMUTE).
static constexpr uint8_t PORT_A_CTRL1 = 0x41;
static constexpr uint8_t PORT_A_CTRL2 = 0x00;
// 0x05: 0 | BMUTE | BOUTS[1:0] | BM/S | BFMT[2:0]
// Port B: Daten vom SRC (BOUTS = 11), Master, 24 Bit I2S -> PCM5102A.
static constexpr uint8_t PORT_B_CTRL1 = 0x39;
// 0x06: 0000 | BCLK[1:0] | BDIV[1:0]  -> Takt MCLK, Teiler 512: 24,576 MHz / 512 = 48 kHz, BCK = 64 fs
static constexpr uint8_t PORT_B_CTRL2 = 0x03;
// 0x07: TXCLK | TXDIV[1:0] | TXIS[1:0] | BLSM | VALID | BSSL
// Sender: Takt MCLK / 512, Daten vom SRC, Blockstart intern erzeugt (BLS als Ausgang), V-Bit = 0 (gültig).
static constexpr uint8_t TX_CTRL1 = 0x7C;
// 0x08: BYPMUX[1:0] | AESMUX | LDMUX | TXBTD | AESOFF | TXMUTE | TXOFF
// AESOUT (CMOS, zum Toslink-Treiber) an, Leitungstreiber TX+/TX- aus (nicht angeschlossen).
static constexpr uint8_t TX_CTRL2 = 0x01;
static constexpr uint8_t TX_CTRL2_TXBTD = 0x08;  // Pufferübernahme sperren, während der Kanalstatus geschrieben wird
static constexpr uint8_t TX_CTRL2_AESOFF = 0x04;  // AESOUT aus: Toslink dunkel (Kanalstatus nicht übernommen)
// 0x09: 00000 | VALSEL | TXCUS[1:0]  -> Kanalstatus/User-Daten vom Host (TXCUS = 01)
static constexpr uint8_t TX_CTRL3 = 0x01;
// 0x2D: 0 | TRACK | 0 | MUTE | SRCCLK[1:0] | SRCIS[1:0]
// SRC: Eingang Port A, Referenz MCLK. TRACK: rechte Dämpfung folgt der linken (eine Schreiboperation).
static constexpr uint8_t SRC_CTRL1_TRACK = 0x40;
static constexpr uint8_t SRC_CTRL1_MUTE = 0x10;
// 0x2E: Dezimationsfilter (Pflicht bei gleicher Ein-/Ausgangsrate), keine Deemphasis, Gruppenlaufzeit 64 Samples
static constexpr uint8_t SRC_CTRL2 = 0x00;
// 0x2F: Ausgangswortbreite 24 Bit
static constexpr uint8_t SRC_CTRL3 = 0x00;

// --- Registerseite 2: Kanalstatus des Senders ---
// Adresse 2n = Kanal 1 Byte n, 2n+1 = Kanal 2 Byte n. Bit 0 des Kanalstatus-Bytes liegt im MSB des Registers.
// Consumer (IEC 60958-3), PCM, Kopieren erlaubt, Kategorie allgemein, Kanalnummer 1/2, 48 kHz, 24 Bit.
static constexpr uint8_t CS_BYTES = 24;
static constexpr uint8_t CS_DEFINED = 5;
static constexpr uint8_t CHANNEL_STATUS[2][CS_DEFINED] = {
    {0x20, 0x00, 0x08, 0x40, 0xD0},  // Kanal 1 (links)
    {0x20, 0x00, 0x04, 0x40, 0xD0},  // Kanal 2 (rechts)
};

static constexpr uint32_t LOCK_SETTLE_MS = 50;     // RDY muss so lange anliegen, bevor der Ausgang frei wird
static constexpr uint32_t LOCK_TIMEOUT_MS = 1000;  // so lange darf das Einrasten nach I2S-Start dauern

static uint8_t channel_status_value(uint8_t address) {
  const uint8_t byte = address / 2;
  return byte < CS_DEFINED ? CHANNEL_STATUS[address % 2][byte] : 0x00;
}

void SRC4382::setup() {
  // Erst den Pegel setzen, dann den Pin als Ausgang schalten: kein kurzes Entstummen, kein Reset-Impuls.
  if (this->mute_pin_ != nullptr) {
    this->mute_pin_->digital_write(true);
    this->mute_pin_->setup();
    this->mute_pin_->digital_write(true);
  }
  this->output_muted_ = true;
  if (this->reset_pin_ != nullptr) {
    this->reset_pin_->digital_write(true);
    this->reset_pin_->setup();
    this->reset_pin_->digital_write(true);
  }
  if (this->ready_pin_ != nullptr)
    this->ready_pin_->setup();

  this->started_ = true;
  this->page_ = -1;
  if (!this->select_page_(0)) {
    ESP_LOGW(TAG, "Keine Antwort auf I2C, setze den SRC zurück");
    this->hard_reset_();
    if (!this->select_page_(0)) {
      ESP_LOGE(TAG, "SRC4382 antwortet nicht (Adresse 0x%02X)", this->address_);
      this->status_set_error(LOG_STR("Keine Antwort auf I2C"));
      return;  // update() versucht es erneut, der Ausgang bleibt stumm
    }
  }

  if (this->settings_intact_()) {
    ESP_LOGI(TAG, "SRC lief bereits weiter (ESP-Neustart): Takte bleiben ungestört");
  } else {
    // Kaltstart: definierter Zustand per Reset-Pin, nicht nur über das RC-Glied am RST.
    this->hard_reset_();
  }
  this->configure_();
}

bool SRC4382::configure_() {
  this->set_output_muted_(true);
  this->configured_ = false;
  this->lock_pending_ = false;

  // Erst alle Blöcke einstellen, dann einschalten. Der Kanalstatus folgt nach dem Einschalten,
  // weil die Puffer des Senders zum abgeschalteten Block gehören.
  bool ok = this->select_page_(0);
  ok = ok && this->sync_register_(REG_PORT_A_CTRL1, PORT_A_CTRL1);
  ok = ok && this->sync_register_(REG_PORT_A_CTRL2, PORT_A_CTRL2);
  ok = ok && this->sync_register_(REG_PORT_B_CTRL1, PORT_B_CTRL1);
  ok = ok && this->sync_register_(REG_PORT_B_CTRL2, PORT_B_CTRL2);
  ok = ok && this->sync_register_(REG_TX_CTRL1, TX_CTRL1);
  ok = ok && this->sync_register_(REG_TX_CTRL3, TX_CTRL3);
  ok = ok && this->sync_register_(REG_SRC_CTRL2, SRC_CTRL2);
  ok = ok && this->sync_register_(REG_SRC_CTRL3, SRC_CTRL3);
  ok = ok && this->write_volume_();
  // 0x01 nur schreiben, nie lesen (siehe REG_POWER_RESET). Den Erfolg zeigt später RDY bzw. der Merker 0x03.
  if (ok && !this->write_byte(REG_POWER_RESET, POWER_ON)) {
    ESP_LOGE(TAG, "Schreiben von Register 0x01 fehlgeschlagen");
    ok = false;
  }
  ok = ok && this->write_channel_status_();

  if (!ok) {
    this->page_ = -1;
    ESP_LOGE(TAG, "Einrichtung fehlgeschlagen, neuer Versuch beim nächsten Update");
    this->status_set_error(LOG_STR("Einrichtung fehlgeschlagen"));
    return false;
  }
  this->status_clear_error();
  this->configured_ = true;
  ESP_LOGI(TAG, "Eingerichtet: Port A I2S-Slave -> SRC -> Port B I2S-Master 48 kHz + S/PDIF");
  return true;
}

bool SRC4382::write_channel_status_() {
  // Erst vergleichen: Ist der Kanalstatus schon richtig (warmer Start), bleibt der Sender unberührt.
  if (!this->select_page_(2))
    return false;
  bool differs = false;
  for (uint8_t addr = 0; addr < 2 * CS_BYTES && !differs; addr++) {
    if (addr == REG_POWER_RESET)
      continue;  // Adresse 0x01 nie lesen, auch nicht auf Seite 2 (Kanal 2, Byte 0 wird nur geschrieben)
    uint8_t value;
    if (!this->read_byte(addr, &value))
      return false;
    differs = value != channel_status_value(addr);
  }

  uint8_t tx_ctrl2 = TX_CTRL2;
  if (differs) {
    // Ab hier ist der Sender nicht im Sollzustand. Erst ein bestätigtes Steuerregister am Ende setzt das Flag
    // wieder, sonst wiederholt update() den ganzen Ablauf.
    this->channel_status_ok_ = false;
    uint8_t mismatches = 0;
    for (uint8_t attempt = 0; attempt < 2; attempt++) {
      // Übernahme in den Sendepuffer sperren und AESOUT abschalten, schreiben, zurücklesen. Puffer und Ausgang
      // gibt erst das Steuerregister am Ende frei, nach korrektem Rücklesen: Toslink sendet nie einen halb
      // geschriebenen oder falschen Kanalstatus, auch nicht während eines Wiederholversuchs. Bricht I2C hier ab,
      // bleibt Toslink dunkel, bis ein späterer Durchlauf das Steuerregister bestätigt.
      if (!this->select_page_(0) || !this->write_byte(REG_TX_CTRL2, TX_CTRL2 | TX_CTRL2_TXBTD | TX_CTRL2_AESOFF))
        return false;
      if (!this->select_page_(2))
        return false;
      for (uint8_t addr = 0; addr < 2 * CS_BYTES; addr++) {
        if (!this->write_byte(addr, channel_status_value(addr)))
          return false;
      }
      mismatches = 0;
      for (uint8_t addr = 0; addr < 2 * CS_BYTES; addr++) {
        if (addr == REG_POWER_RESET)
          continue;
        uint8_t value;
        if (!this->read_byte(addr, &value))
          return false;
        if (value != channel_status_value(addr))
          mismatches++;
      }
      if (mismatches == 0)
        break;
    }
    if (mismatches > 0) {
      // Falsche Kanalstatus-Daten nie senden: Toslink bleibt dunkel, die Klinke spielt weiter.
      // update() versucht es alle 10 s erneut.
      ESP_LOGE(TAG, "Kanalstatus: %u Bytes lesen sich anders zurück als geschrieben, Toslink bleibt aus",
               static_cast<unsigned>(mismatches));
      this->status_set_warning(LOG_STR("Kanalstatus weicht ab, Toslink aus"));
      tx_ctrl2 |= TX_CTRL2_AESOFF;
    }
  }
  const bool ok = this->select_page_(0) && this->sync_register_(REG_TX_CTRL2, tx_ctrl2);
  this->channel_status_ok_ = ok && tx_ctrl2 == TX_CTRL2;
  return ok;
}

uint8_t SRC4382::attenuation_steps_() const {
  const float db = remap<float, float>(this->volume_, 0.0f, 1.0f, this->volume_min_db_, this->volume_max_db_);
  const long steps = std::lround(-db * 2.0f);  // 0,5 dB pro Schritt
  return static_cast<uint8_t>(std::clamp<long>(steps, 0, 255));
}

bool SRC4382::write_volume_() {
  if (!this->started_)
    return true;  // Werte sind gespeichert und werden in setup() geschrieben
  // Ohne MUTE-Pin übernimmt das Mute-Bit auch die Schutz-Stummschaltung.
  const bool mute = this->is_muted_ || (this->mute_pin_ == nullptr && this->output_muted_);
  const uint8_t ctrl1 = SRC_CTRL1_TRACK | (mute ? SRC_CTRL1_MUTE : 0x00);
  const bool ok = this->select_page_(0) && this->sync_register_(REG_SRC_ATT_L, this->attenuation_steps_()) &&
                  this->sync_register_(REG_SRC_CTRL1, ctrl1);
  // Nicht übernommene Werte holt update() nach. Bis dahin hält ein nicht angekommener Mute-Befehl den Ausgang
  // über den MUTE-Pin stumm.
  this->volume_pending_ = !ok;
  if (!ok)
    ESP_LOGW(TAG, "Lautstärke/Mute nicht übernommen, neuer Versuch beim nächsten Update");
  this->apply_mute_pin_();
  return ok;
}

bool SRC4382::settings_intact_() {
  // Nach einem ESP-Neustart: Stehen Port A, Port B und Sender noch auf Sollwert, lief der SRC weiter.
  uint8_t a = 0, b = 0, t = 0;
  return this->select_page_(0) && this->read_byte(REG_PORT_A_CTRL1, &a) && a == PORT_A_CTRL1 &&
         this->read_byte(REG_PORT_B_CTRL1, &b) && b == PORT_B_CTRL1 && this->read_byte(REG_TX_CTRL1, &t) &&
         t == TX_CTRL1;
}

bool SRC4382::sync_register_(uint8_t reg, uint8_t value) {
  if (reg == REG_POWER_RESET)
    return this->write_byte(reg, value);  // nie lesen, siehe REG_POWER_RESET
  uint8_t current = 0;
  if (this->read_byte(reg, &current) && current == value)
    return true;
  // Zwei Versuche. Liest sich der Wert danach immer noch anders zurück, gilt die Einrichtung als gescheitert:
  // Der Ausgang bleibt stumm, statt mit falscher Lautstärke oder falschem Format zu spielen.
  for (uint8_t attempt = 0; attempt < 2; attempt++) {
    if (!this->write_byte(reg, value)) {
      ESP_LOGE(TAG, "Schreiben von Register 0x%02X fehlgeschlagen", reg);
      return false;
    }
    if (!this->read_byte(reg, &current)) {
      ESP_LOGE(TAG, "Lesen von Register 0x%02X fehlgeschlagen", reg);
      return false;
    }
    if (current == value)
      return true;
  }
  ESP_LOGE(TAG, "Register 0x%02X: geschrieben 0x%02X, gelesen 0x%02X", reg, value, current);
  return false;
}

bool SRC4382::select_page_(uint8_t page) {
  if (this->page_ == page)
    return true;
  if (!this->write_byte(REG_PAGE, page)) {
    this->page_ = -1;
    return false;
  }
  this->page_ = page;
  return true;
}

void SRC4382::set_output_muted_(bool muted) {
  this->output_muted_ = muted;
  if (this->mute_pin_ != nullptr) {
    this->apply_mute_pin_();
  } else if (this->configured_) {
    this->write_volume_();
  }
}

void SRC4382::apply_mute_pin_() {
  if (this->mute_pin_ != nullptr)
    this->mute_pin_->digital_write(this->output_muted_ || (this->volume_pending_ && this->is_muted_));
}

void SRC4382::hard_reset_() {
  this->page_ = -1;
  if (this->reset_pin_ == nullptr)
    return;
  this->reset_pin_->digital_write(false);
  delay(10);  // RST hat 10 kΩ / 100 nF: 10 ms low reichen sicher
  this->reset_pin_->digital_write(true);
  delay(10);  // Datenblatt: mindestens 500 µs nach dem Reset bis zum ersten I2C-Zugriff
}

void SRC4382::on_audio_started() {
  // Ab jetzt liegt ein I2S-Takt an Port A an: Rastet der SRC nicht ein, soll das im Log stehen.
  this->audio_started_ = true;
  this->audio_started_ms_ = millis();
  this->lock_warned_ = false;
}

void SRC4382::loop() {
  if (!this->configured_)
    return;
  const bool locked = this->ready_pin_ == nullptr || !this->ready_pin_->digital_read();  // RDY low-aktiv
  if (!locked) {
    this->lock_pending_ = false;
    if (!this->output_muted_) {
      this->set_output_muted_(true);
      // Meist hat der Lautsprecher den I2S-Takt angehalten (Stopp, OTA). Das gilt als Ende der Wiedergabe;
      // die Warnung „rastet nicht ein“ wird erst mit dem nächsten on_audio_started() wieder scharf.
      this->audio_started_ = false;
      ESP_LOGI(TAG, "SRC nicht mehr eingerastet (I2S angehalten oder Taktverlust): Ausgang stumm");
    }
    if (this->audio_started_ && !this->lock_warned_ && millis() - this->audio_started_ms_ > LOCK_TIMEOUT_MS) {
      this->lock_warned_ = true;
      ESP_LOGW(TAG, "I2S läuft seit %u ms, aber der SRC rastet nicht ein (RDY bleibt high)",
               static_cast<unsigned>(LOCK_TIMEOUT_MS));
      this->status_set_warning(LOG_STR("SRC rastet nicht ein"));
    }
    return;
  }
  if (this->lock_warned_) {
    this->lock_warned_ = false;
    this->status_clear_warning();
  }
  if (!this->output_muted_)
    return;
  const uint32_t now = millis();
  if (!this->lock_pending_) {
    this->lock_pending_ = true;
    this->lock_since_ = now;
    return;
  }
  if (now - this->lock_since_ >= LOCK_SETTLE_MS) {
    this->lock_pending_ = false;
    this->set_output_muted_(false);
    ESP_LOGI(TAG, "SRC eingerastet: Ausgang frei");
  }
}

void SRC4382::update() {
  if (!this->started_)
    return;
  uint8_t marker = 0;
  if (!this->select_page_(0) || !this->read_byte(REG_PORT_A_CTRL1, &marker)) {
    this->page_ = -1;
    this->set_output_muted_(true);
    this->configured_ = false;
    ESP_LOGW(TAG, "Keine Antwort auf I2C");
    this->status_set_warning(LOG_STR("Keine Antwort auf I2C"));
    this->hard_reset_();
    this->configure_();
    return;
  }
  if (!this->configured_ || marker != PORT_A_CTRL1) {
    if (this->configured_)
      ESP_LOGW(TAG, "SRC hat seine Einstellungen verloren (0x03 = 0x%02X), richte neu ein", marker);
    if (marker != PORT_A_CTRL1)
      this->hard_reset_();
    // Eine Kanalstatus-Warnung aus configure_() bleibt stehen, bis Toslink wieder läuft.
    if (this->configure_() && this->channel_status_ok_)
      this->status_clear_warning();
    return;
  }
  if (this->volume_pending_ && !this->write_volume_()) {
    this->status_set_warning(LOG_STR("Lautstärke/Mute nicht übernommen"));
    return;
  }
  if (!this->channel_status_ok_) {
    if (!this->write_channel_status_() || !this->channel_status_ok_) {
      this->status_set_warning(LOG_STR("Kanalstatus weicht ab, Toslink aus"));
      return;
    }
    ESP_LOGI(TAG, "Kanalstatus übernommen: Toslink wieder an");
  }
  this->status_clear_warning();
}

void SRC4382::on_shutdown() {
  // Vor Neustart und OTA sofort stumm. Der SRC blendet über seine Soft-Mute-Rampe aus,
  // Oszillator und Ausgangstakte laufen weiter.
  this->set_output_muted_(true);
}

void SRC4382::dump_config() {
  ESP_LOGCONFIG(TAG, "SRC4382:");
  LOG_I2C_DEVICE(this);
  ESP_LOGCONFIG(TAG,
                "  Lautstärkebereich: %.1f dB bis %.1f dB\n"
                "  Eingerichtet: %s\n"
                "  Ausgang stumm: %s",
                this->volume_min_db_, this->volume_max_db_, YESNO(this->configured_), YESNO(this->output_muted_));
  LOG_PIN("  Reset-Pin: ", this->reset_pin_);
  LOG_PIN("  Mute-Pin: ", this->mute_pin_);
  LOG_PIN("  Ready-Pin: ", this->ready_pin_);
  LOG_UPDATE_INTERVAL(this);
}

bool SRC4382::set_mute_off() {
  this->is_muted_ = false;
  return this->write_volume_();
}

bool SRC4382::set_mute_on() {
  this->is_muted_ = true;
  return this->write_volume_();
}

bool SRC4382::set_volume(float volume) {
  this->volume_ = std::clamp(volume, 0.0f, 1.0f);
  return this->write_volume_();
}

}  // namespace esphome::src4382
