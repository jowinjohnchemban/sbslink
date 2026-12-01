// SBSLink bridge - ESP32 USB-serial <-> SMBus bridge for a smart battery gauge.
//
// The ESP32 only moves raw SMBus transactions; all decoding, logging and
// investigation logic lives in the sbslink host tool (host/). Flash once,
// iterate on the PC. Protocol: docs/bridge-protocol.md.
//
// Writes are compiled in only with CONFIG_SBSLINK_ENABLE_WRITES=y and, even
// then, are rejected until the PC sends ARM (reset or DISARM clears it).

#include <ctype.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/uart.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "esp_app_desc.h"
#include "esp_timer.h"
#include "led.h"
#include "smbus.h"

// Protocol version (what the host checks). The firmware build label is separate:
// esp_app_get_description()->version, from version.txt in CI or `git describe`
// locally, so every build carries its commit id.
#define BRIDGE_VERSION "2"
#define DEFAULT_ADDR   0x0B
#define LINE_LEN       96

#define LED_OK_MS        25    // short flash: request answered OK
#define LED_ERR_MS       250   // long flash: ERR reply
#define LED_HEARTBEAT_MS 2000  // idle blip interval
#define LED_BLIP_MS      15

#if CONFIG_SBSLINK_INTERNAL_PULLUPS
#define INTERNAL_PULLUPS true
#else
#define INTERNAL_PULLUPS false
#endif

#if CONFIG_SBSLINK_ENABLE_WRITES
#define WRITES_STATE "compiled-in (disarmed)"
#else
#define WRITES_STATE "disabled"
#endif

static uint8_t s_addr = DEFAULT_ADDR;
static bool s_armed;
static bool s_last_reply_err;

// ---------------------------------------------------------------------------
// Reply helpers - every reply is exactly one line starting with OK or ERR
// ---------------------------------------------------------------------------
static void reply(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void reply(const char *fmt, ...)
{
    s_last_reply_err = strncmp(fmt, "ERR", 3) == 0;
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
    printf("\n");
    fflush(stdout);
}

static void reply_smb_error(smb_result_t r)
{
    switch (r) {
    case SMB_NACK:       reply("ERR NACK not acknowledged"); break;
    case SMB_TIMEOUT:    reply("ERR TIMEOUT bus timeout"); break;
    case SMB_BAD_LENGTH: reply("ERR BADLEN invalid block length"); break;
    default:             reply("ERR BUS bus error"); break;
    }
}

// ---------------------------------------------------------------------------
// Parsing helpers
// ---------------------------------------------------------------------------
static bool parse_hex(const char *s, unsigned max, unsigned *out)
{
    if (!s || !*s) return false;
    char *end;
    unsigned long v = strtoul(s, &end, 16);
    if (*end != '\0' || v > max) return false;
    *out = (unsigned)v;
    return true;
}

static int parse_hex_bytes(const char *s, uint8_t *buf, int max)
{
    size_t n = strlen(s);
    if (n == 0 || n % 2 || (int)(n / 2) > max) return -1;
    for (size_t i = 0; i < n / 2; i++) {
        char pair[3] = { s[2 * i], s[2 * i + 1], 0 };
        if (!isxdigit((unsigned char)pair[0]) || !isxdigit((unsigned char)pair[1])) return -1;
        buf[i] = (uint8_t)strtoul(pair, NULL, 16);
    }
    return (int)(n / 2);
}

static bool writes_allowed(void)
{
#if CONFIG_SBSLINK_ENABLE_WRITES
    if (!s_armed) {
        reply("ERR DISARMED send ARM first");
        return false;
    }
    return true;
#else
    reply("ERR WRITES_DISABLED firmware built without CONFIG_SBSLINK_ENABLE_WRITES");
    return false;
#endif
}

// ---------------------------------------------------------------------------
// Command dispatcher
// ---------------------------------------------------------------------------
// ManufacturerAccess read queries allowed without ARM (MQ command).
// These subcommands are documented as read-only, sealed-mode-safe queries in
// TI's bq20z (SLUU313A/SLUU485A), bq30z (SLUU852A) and bq40z (SLUUCH2/
// SLUUAQ3A) manuals: DeviceType, FirmwareVersion, HardwareVersion and the
// SafetyAlert..ManufacturingStatus status reads. Anything else written to
// ManufacturerAccess (seal, FET toggles, resets...) still needs WW + ARM.
static bool mac_query_allowed(unsigned sub)
{
    return (sub >= 0x0001 && sub <= 0x0003) || (sub >= 0x0050 && sub <= 0x0057);
}

static void handle_line(char *line)
{
    for (char *p = line; *p; p++) *p = (char)toupper((unsigned char)*p);

    char *argv[4] = { 0 };
    int argc = 0;
    char *save = NULL;
    for (char *tok = strtok_r(line, " \t", &save); tok && argc < 4; tok = strtok_r(NULL, " \t", &save)) {
        argv[argc++] = tok;
    }
    if (argc == 0) return;
    const char *cmd = argv[0];
    unsigned a, b;

    if (!strcmp(cmd, "PING") && argc == 1) {
        reply("OK SBSLINK-BRIDGE %s ADDR=%02X ARMED=%d FW=%s", BRIDGE_VERSION, s_addr, s_armed,
              esp_app_get_description()->version);

    } else if (!strcmp(cmd, "SCAN") && argc == 1) {
        uint8_t found[112];
        int n = smbus_scan(found, sizeof(found));
        printf("OK");
        for (int i = 0; i < n; i++) printf(" %02X", found[i]);
        reply("%s", "");

    } else if (!strcmp(cmd, "ADDR") && argc == 2 && parse_hex(argv[1], 0x7F, &a)) {
        if (smbus_set_address((uint8_t)a) != ESP_OK) {
            reply("ERR BUS could not set address");
            return;
        }
        s_addr = (uint8_t)a;
        reply("OK");

    } else if (!strcmp(cmd, "RW") && argc == 2 && parse_hex(argv[1], 0xFF, &a)) {
        uint16_t w;
        smb_result_t r = smbus_read_word((uint8_t)a, &w);
        if (r == SMB_OK) reply("OK %04X", w);
        else reply_smb_error(r);

    } else if (!strcmp(cmd, "RB") && argc == 2 && parse_hex(argv[1], 0xFF, &a)) {
        uint8_t buf[32], len = 0;
        smb_result_t r = smbus_read_block((uint8_t)a, buf, sizeof(buf), &len);
        if (r != SMB_OK) {
            reply_smb_error(r);
            return;
        }
        printf("OK %02X ", len);
        for (int i = 0; i < len; i++) printf("%02X", buf[i]);
        reply("%s", "");

    } else if (!strcmp(cmd, "MQ") && argc == 2 && parse_hex(argv[1], 0xFFFF, &a)) {
        if (!mac_query_allowed(a)) {
            reply("ERR NOTALLOWED not a read-only query subcommand");
            return;
        }
        smb_result_t r = smbus_write_word(0x00, (uint16_t)a);  // ManufacturerAccess
        if (r == SMB_OK) reply("OK");
        else reply_smb_error(r);

    } else if (!strcmp(cmd, "ARM") && argc == 1) {
#if CONFIG_SBSLINK_ENABLE_WRITES
        s_armed = true;
        led_set_armed(true);
        reply("OK ARMED");
#else
        reply("ERR WRITES_DISABLED firmware built without CONFIG_SBSLINK_ENABLE_WRITES");
#endif

    } else if (!strcmp(cmd, "DISARM") && argc == 1) {
        s_armed = false;
        led_set_armed(false);
        reply("OK DISARMED");

    } else if (!strcmp(cmd, "WW") && argc == 3 && parse_hex(argv[1], 0xFF, &a) &&
               parse_hex(argv[2], 0xFFFF, &b)) {
        if (!writes_allowed()) return;
        smb_result_t r = smbus_write_word((uint8_t)a, (uint16_t)b);
        if (r == SMB_OK) reply("OK");
        else reply_smb_error(r);

    } else if (!strcmp(cmd, "WB") && argc == 3 && parse_hex(argv[1], 0xFF, &a)) {
        uint8_t buf[32];
        int n = parse_hex_bytes(argv[2], buf, sizeof(buf));
        if (n < 0) {
            reply("ERR SYNTAX block data must be 1-32 hex bytes");
            return;
        }
        if (!writes_allowed()) return;
        smb_result_t r = smbus_write_block((uint8_t)a, buf, (uint8_t)n);
        if (r == SMB_OK) reply("OK");
        else reply_smb_error(r);

    } else {
        reply("ERR SYNTAX unknown command or bad arguments");
    }
}

// ---------------------------------------------------------------------------
// Entry point
// ---------------------------------------------------------------------------
void app_main(void)
{
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM_0, 512, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(smbus_init(CONFIG_SBSLINK_SDA_GPIO, CONFIG_SBSLINK_SCL_GPIO,
                               CONFIG_SBSLINK_SMBUS_HZ, INTERNAL_PULLUPS, DEFAULT_ADDR));
    led_init(CONFIG_SBSLINK_LED_GPIO);
    led_boot_blink();

    printf("# sbslink-bridge v" BRIDGE_VERSION " build %s SDA=%d SCL=%d %dHz LED=%d writes=" WRITES_STATE "\n",
           esp_app_get_description()->version, CONFIG_SBSLINK_SDA_GPIO, CONFIG_SBSLINK_SCL_GPIO,
           CONFIG_SBSLINK_SMBUS_HZ, CONFIG_SBSLINK_LED_GPIO);
    printf("# READY\n");
    fflush(stdout);

    char line[LINE_LEN];
    size_t pos = 0;
    bool overflow = false;
    int64_t last_activity_ms = 0;
    for (;;) {
        int64_t now_ms = esp_timer_get_time() / 1000;
        if (now_ms - last_activity_ms >= LED_HEARTBEAT_MS) {
            led_pulse(LED_BLIP_MS);
            last_activity_ms = now_ms;
        }

        uint8_t ch;
        if (uart_read_bytes(UART_NUM_0, &ch, 1, pdMS_TO_TICKS(100)) != 1) continue;
        if (ch == '\r' || ch == '\n') {
            if (overflow) {
                reply("ERR SYNTAX line too long");
            } else if (pos > 0) {
                line[pos] = '\0';
                handle_line(line);
            }
            if (overflow || pos > 0) {
                led_pulse(s_last_reply_err ? LED_ERR_MS : LED_OK_MS);
                last_activity_ms = esp_timer_get_time() / 1000;
            }
            pos = 0;
            overflow = false;
        } else if (pos < sizeof(line) - 1) {
            line[pos++] = (char)ch;
        } else {
            overflow = true;
        }
    }
}
