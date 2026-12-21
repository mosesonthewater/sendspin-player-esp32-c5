"""audio_dac-Plattform für den TI SRC4382 (Sendspin-Player Rev. A).

Richtet den SRC4382 über I2C ein: Port A = I2S-Slave vom ESP, SRC auf den 24,576-MHz-Oszillator,
Port B = I2S-Master zum PCM5102A (48 kHz), S/PDIF-Sender (AESOUT) mit Kanalstatus für Toslink.
Lautstärke und Stummschaltung übernimmt der SRC (0,5-dB-Schritte), der ESP rechnet dann keine
Software-Lautstärke mehr.
"""

from esphome import pins
import esphome.codegen as cg
from esphome.components import i2c
from esphome.components.audio_dac import AudioDac
import esphome.config_validation as cv
from esphome.const import CONF_RESET_PIN
from esphome.types import ConfigType

DEPENDENCIES = ["i2c"]

CONF_MUTE_PIN = "mute_pin"
CONF_READY_PIN = "ready_pin"
CONF_VOLUME_MIN = "volume_min"
CONF_VOLUME_MAX = "volume_max"

src4382_ns = cg.esphome_ns.namespace("src4382")
SRC4382 = src4382_ns.class_(
    "SRC4382", AudioDac, cg.PollingComponent, i2c.I2CDevice
)

# Dämpfungsregister: 0 ... 255 Schritte zu 0,5 dB
_ATTENUATION_RANGE = cv.float_range(min=-127.5, max=0.0)


def _validate_volume_range(config: ConfigType) -> ConfigType:
    if config[CONF_VOLUME_MIN] >= config[CONF_VOLUME_MAX]:
        raise cv.Invalid(f"{CONF_VOLUME_MIN} muss kleiner als {CONF_VOLUME_MAX} sein")
    return config


CONFIG_SCHEMA = cv.All(
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(SRC4382),
            # RST (low-aktiv). Nur zur Wiederbelebung, wenn der Chip nicht antwortet; beim normalen
            # ESP-Neustart wird der SRC nicht zurückgesetzt (Takte zum DAC laufen weiter).
            cv.Optional(CONF_RESET_PIN): pins.gpio_output_pin_schema,
            # MUTE (high = stumm). Bleibt high, bis der SRC eingerastet ist; beim Herunterfahren sofort high.
            cv.Optional(CONF_MUTE_PIN): pins.gpio_output_pin_schema,
            # RDY (low = Ratenschätzer eingerastet).
            cv.Optional(CONF_READY_PIN): pins.gpio_input_pin_schema,
            # Abbildung Lautstärke 0 ... 100 % -> dB, linear in dB (wie die Software-Lautstärke von ESPHome)
            cv.Optional(CONF_VOLUME_MIN, default="-49dB"): cv.All(
                cv.decibel, _ATTENUATION_RANGE
            ),
            cv.Optional(CONF_VOLUME_MAX, default="0dB"): cv.All(
                cv.decibel, _ATTENUATION_RANGE
            ),
        }
    )
    .extend(cv.polling_component_schema("10s"))
    .extend(i2c.i2c_device_schema(0x70)),
    _validate_volume_range,
)


async def to_code(config: ConfigType) -> None:
    var = await i2c.new_i2c_component(config)
    await cg.add_pin(var.set_reset_pin, config.get(CONF_RESET_PIN))
    await cg.add_pin(var.set_mute_pin, config.get(CONF_MUTE_PIN))
    await cg.add_pin(var.set_ready_pin, config.get(CONF_READY_PIN))
    cg.add(var.set_volume_range(config[CONF_VOLUME_MIN], config[CONF_VOLUME_MAX]))
