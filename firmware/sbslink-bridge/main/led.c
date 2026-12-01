#include "led.h"

#include "driver/gpio.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static int s_gpio = -1;
static bool s_base;              // resting level: on while armed
static esp_timer_handle_t s_timer;

static void restore(void *arg)
{
    (void)arg;
    gpio_set_level(s_gpio, s_base);
}

void led_init(int gpio)
{
    if (gpio < 0) return;
    s_gpio = gpio;
    gpio_reset_pin(s_gpio);
    gpio_set_direction(s_gpio, GPIO_MODE_OUTPUT);
    gpio_set_level(s_gpio, 0);
    const esp_timer_create_args_t args = { .callback = restore, .name = "led" };
    if (esp_timer_create(&args, &s_timer) != ESP_OK) s_gpio = -1;
}

void led_boot_blink(void)
{
    if (s_gpio < 0) return;
    for (int i = 0; i < 3; i++) {
        gpio_set_level(s_gpio, 1);
        vTaskDelay(pdMS_TO_TICKS(80));
        gpio_set_level(s_gpio, 0);
        vTaskDelay(pdMS_TO_TICKS(80));
    }
}

void led_pulse(int ms)
{
    if (s_gpio < 0) return;
    esp_timer_stop(s_timer);  // restart if a pulse is already running
    gpio_set_level(s_gpio, !s_base);
    esp_timer_start_once(s_timer, (uint64_t)ms * 1000);
}

void led_set_armed(bool armed)
{
    if (s_gpio < 0) return;
    s_base = armed;
    if (!esp_timer_is_active(s_timer)) gpio_set_level(s_gpio, s_base);
}
