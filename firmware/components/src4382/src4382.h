#pragma once

#include "esphome/components/audio_dac/audio_dac.h"
#include "esphome/components/i2c/i2c.h"
#include "esphome/core/component.h"
#include "esphome/core/gpio.h"
#include "esphome/core/hal.h"

namespace esphome::src4382 {

/// TI SRC4382 als Taktgrenze zwischen ESP und Audio-Ausgängen.
///
/// Port A: I2S-Slave (Daten und Takte vom ESP) -> SRC -> Port B: I2S-Master zum DAC und S/PDIF-Sender (AESOUT).
/// Alle Ausgangstakte kommen vom Oszillator an MCLK (24,576 MHz, geteilt durch 512 = 48 kHz).
///
/// Ausgang stumm, solange der SRC nicht eingerastet ist (RDY), beim Herunterfahren sofort stumm.
/// Lautstärke und Mute des Lautsprechers setzt der SRC selbst um (Dämpfung in 0,5-dB-Schritten, Soft-Mute).
class SRC4382 final : public audio_dac::AudioDac, public PollingComponent, public i2c::I2CDevice {
 public:
  void setup() override;
  void loop() override;
  void update() override;
  void dump_config() override;
  void on_shutdown() override;
  float get_setup_priority() const override { return setup_priority::IO; }

  void set_reset_pin(GPIOPin *pin) { this->reset_pin_ = pin; }
  void set_mute_pin(GPIOPin *pin) { this->mute_pin_ = pin; }
  void set_ready_pin(GPIOPin *pin) { this->ready_pin_ = pin; }
  void set_volume_range(float min_db, float max_db) {
    this->volume_min_db_ = min_db;
    this->volume_max_db_ = max_db;
  }

  // audio_dac::AudioDac
  bool set_mute_off() override;
  bool set_mute_on() override;
  bool set_volume(float volume) override;
  bool is_muted() override { return this->is_muted_; }
  float volume() override { return this->volume_; }
  void on_audio_started() override;

 protected:
  /// Alle Register auf Sollwert bringen. Schreibt nur, was abweicht: Bei einem warmen Start (ESP neu gestartet,
  /// SRC lief weiter) bleiben die Takte zum DAC und der S/PDIF-Strom ungestört.
  bool configure_();
  bool write_channel_status_();
  bool write_volume_();
  /// Lesen, bei Abweichung schreiben und zurücklesen (zwei Versuche). false, wenn der Chip nicht antwortet
  /// oder der Wert sich nicht übernehmen lässt.
  bool sync_register_(uint8_t reg, uint8_t value);
  bool select_page_(uint8_t page);
  uint8_t attenuation_steps_() const;
  void set_output_muted_(bool muted);
  /// MUTE-Pin = Schutz-Stummschaltung oder ein Mute-Befehl, der per I2C noch nicht angekommen ist.
  void apply_mute_pin_();
  void hard_reset_();
  /// Merker-Register (Port A/B, Sender) stehen noch auf Sollwert: der SRC lief über einen ESP-Neustart weiter.
  bool settings_intact_();

  GPIOPin *reset_pin_{nullptr};
  GPIOPin *mute_pin_{nullptr};
  GPIOPin *ready_pin_{nullptr};

  float volume_{1.0f};
  float volume_min_db_{-49.0f};
  float volume_max_db_{0.0f};

  bool started_{false};       // setup() ist gelaufen, I2C darf benutzt werden
  bool configured_{false};    // alle Register stehen auf Sollwert
  bool output_muted_{true};   // Zustand der Schutz-Stummschaltung (MUTE-Pin)
  bool volume_pending_{false};  // Lautstärke/Mute per I2C nicht übernommen, update() holt es nach
  bool channel_status_ok_{true};  // false: Kanalstatus/Sender nicht bestätigt, AESOUT (Toslink) bleibt aus
  bool lock_pending_{false};  // RDY ist aktiv, Wartezeit läuft
  uint32_t lock_since_{0};
  bool audio_started_{false};  // der Lautsprecher meldet laufende I2S-Takte
  uint32_t audio_started_ms_{0};
  bool lock_warned_{false};
  int16_t page_{-1};          // zuletzt gewählte Registerseite, -1 = unbekannt
};

}  // namespace esphome::src4382
