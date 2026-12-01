#pragma once
// SMBus transport over the ESP-IDF I2C master driver (ESP-IDF 6.1).
// Words are little-endian. Block transfers carry a leading byte count (max 32).
// PEC is not used.

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

typedef enum {
    SMB_OK = 0,
    SMB_NACK,        // device or command not acknowledged
    SMB_TIMEOUT,
    SMB_BAD_LENGTH,  // block count byte out of range
    SMB_BUS_ERROR,
} smb_result_t;

esp_err_t    smbus_init(int sda, int scl, uint32_t hz, bool internal_pullups, uint8_t addr);
esp_err_t    smbus_set_address(uint8_t addr);
int          smbus_scan(uint8_t *found, size_t max);
smb_result_t smbus_read_word(uint8_t cmd, uint16_t *out);
smb_result_t smbus_read_block(uint8_t cmd, uint8_t *buf, uint8_t max_len, uint8_t *len);
smb_result_t smbus_write_word(uint8_t cmd, uint16_t value);
smb_result_t smbus_write_block(uint8_t cmd, const uint8_t *data, uint8_t len);
