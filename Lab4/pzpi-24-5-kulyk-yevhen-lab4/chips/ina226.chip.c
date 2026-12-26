// Модель давача INA226 із шунтом 0,02 Ом для симулятора Wokwi.
// Відтворює регістри напруги й ідентифікації, потрібні мікропрограмі.

#include "wokwi-api.h"
#include <stdint.h>
#include <stdlib.h>

#define I2C_ADDRESS 0x40
#define SHUNT_OHM 0.02f
#define SHUNT_LSB_V 0.0000025f
#define BUS_LSB_V 0.00125f
// Кожне сімнадцяте зчитування струму може містити викид.
#define SPIKE_PERIOD 17
#define SPIKE_FACTOR 1.9f

enum {
  REG_CONFIG = 0x00,
  REG_SHUNT_VOLTAGE = 0x01,
  REG_BUS_VOLTAGE = 0x02,
  REG_MANUFACTURER_ID = 0xFE,
  REG_DIE_ID = 0xFF,
};

typedef struct {
  uint32_t voltage;
  uint32_t current;
  uint32_t spikes;
  uint32_t offline;
  uint8_t reg;
  uint8_t byte_index;
  uint16_t value;
  uint16_t config;
  uint32_t read_count;
} chip_state_t;

static float noise(float amplitude) {
  return amplitude * (2.0f * rand() / RAND_MAX - 1.0f);
}

static int16_t clamp_int16(float value) {
  if (value > INT16_MAX) return INT16_MAX;
  if (value < INT16_MIN) return INT16_MIN;
  return (int16_t)value;
}

static uint16_t read_register(chip_state_t *chip) {
  switch (chip->reg) {
    case REG_CONFIG:
      return chip->config;
    case REG_SHUNT_VOLTAGE: {
      float current = attr_read_float(chip->current) + noise(0.002f);
      chip->read_count++;
      if (attr_read_float(chip->spikes) > 0.5f && chip->read_count % SPIKE_PERIOD == 0) {
        current *= SPIKE_FACTOR;
      }
      return (uint16_t)clamp_int16(current * SHUNT_OHM / SHUNT_LSB_V);
    }
    case REG_BUS_VOLTAGE:
      return (uint16_t)clamp_int16((attr_read_float(chip->voltage) + noise(0.003f)) / BUS_LSB_V);
    case REG_MANUFACTURER_ID:
      return 0x5449;
    case REG_DIE_ID:
      return 0x2260;
    default:
      return 0;
  }
}

static bool on_connect(void *user_data, uint32_t address, bool is_read) {
  chip_state_t *chip = user_data;
  if (attr_read_float(chip->offline) > 0.5f) return false;
  chip->byte_index = 0;
  if (is_read) chip->value = read_register(chip);
  return true;
}

static uint8_t on_read(void *user_data) {
  chip_state_t *chip = user_data;
  return chip->byte_index++ == 0 ? chip->value >> 8 : chip->value & 0xFF;
}

static bool on_write(void *user_data, uint8_t data) {
  chip_state_t *chip = user_data;
  if (chip->byte_index == 0) {
    chip->reg = data;
  } else if (chip->byte_index == 1) {
    chip->value = data << 8;
  } else if (chip->reg == REG_CONFIG) {
    chip->config = chip->value | data;
  }
  chip->byte_index++;
  return true;
}

void chip_init(void) {
  chip_state_t *chip = calloc(1, sizeof(chip_state_t));
  chip->voltage = attr_init_float("voltage", 5.0f);
  chip->current = attr_init_float("current", 0.0f);
  chip->spikes = attr_init_float("spikes", 0.0f);
  chip->offline = attr_init_float("offline", 0.0f);
  chip->config = 0x4127;

  const i2c_config_t config = {
    .user_data = chip,
    .address = I2C_ADDRESS,
    .scl = pin_init("SCL", INPUT),
    .sda = pin_init("SDA", INPUT),
    .connect = on_connect,
    .read = on_read,
    .write = on_write,
  };
  i2c_init(&config);
}
