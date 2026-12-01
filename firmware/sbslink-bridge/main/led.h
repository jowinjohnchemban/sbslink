#pragma once
// Status LED: heartbeat when idle, short flash per OK reply, long flash per
// error, steady on while writes are armed. gpio < 0 disables it.

#include <stdbool.h>

void led_init(int gpio);
void led_boot_blink(void);
void led_pulse(int ms);        // briefly invert the LED
void led_set_armed(bool armed);
