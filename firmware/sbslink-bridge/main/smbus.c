#include "smbus.h"

#include <string.h>
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define SMBUS_RETRIES   3
#define XFER_TIMEOUT_MS 50

static i2c_master_bus_handle_t s_bus;
static i2c_master_dev_handle_t s_dev;
static uint32_t s_hz;

static esp_err_t add_device(uint8_t addr)
{
    i2c_device_config_t dev_cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = addr,
        .scl_speed_hz = s_hz,
    };
    return i2c_master_bus_add_device(s_bus, &dev_cfg, &s_dev);
}

esp_err_t smbus_init(int sda, int scl, uint32_t hz, bool internal_pullups, uint8_t addr)
{
    i2c_master_bus_config_t bus_cfg = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = sda,
        .scl_io_num = scl,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = internal_pullups,
    };
    esp_err_t err = i2c_new_master_bus(&bus_cfg, &s_bus);
    if (err != ESP_OK) return err;

    // The driver logs every NACK as an error; sealed-mode registers NACK by
    // design and the UART carries the bridge protocol, so silence it.
    esp_log_level_set("i2c.master", ESP_LOG_NONE);

    s_hz = hz;
    return add_device(addr);
}

esp_err_t smbus_set_address(uint8_t addr)
{
    esp_err_t err = i2c_master_bus_rm_device(s_dev);
    if (err != ESP_OK) return err;
    return add_device(addr);
}

static smb_result_t map_err(esp_err_t e)
{
    switch (e) {
    case ESP_OK:            return SMB_OK;
    case ESP_ERR_TIMEOUT:   return SMB_TIMEOUT;
    case ESP_ERR_INVALID_RESPONSE:  // IDF 6.x: NACK received
    case ESP_ERR_NOT_FOUND:         // probe: no ACK
    case ESP_FAIL:          return SMB_NACK;
    default:                return SMB_BUS_ERROR;
    }
}

int smbus_scan(uint8_t *found, size_t max)
{
    int n = 0;
    for (uint16_t a = 0x08; a < 0x78 && (size_t)n < max; a++) {
        if (i2c_master_probe(s_bus, a, XFER_TIMEOUT_MS) == ESP_OK) found[n++] = (uint8_t)a;
    }
    return n;
}

smb_result_t smbus_read_word(uint8_t cmd, uint16_t *out)
{
    smb_result_t r = SMB_BUS_ERROR;
    for (int i = 0; i < SMBUS_RETRIES; i++) {
        uint8_t rx[2];
        r = map_err(i2c_master_transmit_receive(s_dev, &cmd, 1, rx, 2, XFER_TIMEOUT_MS));
        if (r == SMB_OK) {
            *out = (uint16_t)rx[0] | ((uint16_t)rx[1] << 8);
            return SMB_OK;
        }
        vTaskDelay(pdMS_TO_TICKS(5));
    }
    return r;
}

smb_result_t smbus_read_block(uint8_t cmd, uint8_t *buf, uint8_t max_len, uint8_t *len)
{
    smb_result_t r = SMB_BUS_ERROR;
    for (int i = 0; i < SMBUS_RETRIES; i++) {
        uint8_t rx[33];
        r = map_err(i2c_master_transmit_receive(s_dev, &cmd, 1, rx, sizeof(rx), XFER_TIMEOUT_MS));
        if (r == SMB_OK) {
            uint8_t count = rx[0];
            if (count > 32) {
                r = SMB_BAD_LENGTH;
            } else {
                *len = count < max_len ? count : max_len;
                memcpy(buf, &rx[1], *len);
                return SMB_OK;
            }
        }
        vTaskDelay(pdMS_TO_TICKS(5));
    }
    return r;
}

smb_result_t smbus_write_word(uint8_t cmd, uint16_t value)
{
    uint8_t tx[3] = { cmd, (uint8_t)(value & 0xFF), (uint8_t)(value >> 8) };
    return map_err(i2c_master_transmit(s_dev, tx, sizeof(tx), XFER_TIMEOUT_MS));
}

smb_result_t smbus_write_block(uint8_t cmd, const uint8_t *data, uint8_t len)
{
    if (len > 32) return SMB_BAD_LENGTH;
    uint8_t tx[34];
    tx[0] = cmd;
    tx[1] = len;
    memcpy(&tx[2], data, len);
    return map_err(i2c_master_transmit(s_dev, tx, len + 2, XFER_TIMEOUT_MS));
}
