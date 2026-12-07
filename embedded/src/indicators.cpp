#include "device.hpp"
#include "hardware/clocks.h"
#include "hardware/pio.h"
#include "hardware/pwm.h"
#include "pixel.pio.h"

static uint sm;
// pins for the red led the buzzer and the colour pixel
static constexpr uint red = 7, buzzer = 20, pixel = 6;
// sets up the led the buzzer tone and the pixel program and turns all off
void init_outputs() {
    gpio_init(red);
    gpio_put(red, false);
    gpio_set_dir(red, GPIO_OUT);
    auto slice = pwm_gpio_to_slice_num(buzzer);
    pwm_config cfg = pwm_get_default_config();
    pwm_config_set_clkdiv(&cfg, clock_get_hz(clk_sys) / 1000000.f);
    pwm_config_set_wrap(&cfg, 999);
    pwm_init(slice, &cfg, true);
    pwm_set_gpio_level(buzzer, 0);
    gpio_set_function(buzzer, GPIO_FUNC_PWM);
    uint offset = pio_add_program(pio0, &pixel_program);
    sm = pio_claim_unused_sm(pio0,true);
    auto pcfg = pixel_program_get_default_config(offset);
    sm_config_set_sideset_pins(&pcfg,pixel);
    sm_config_set_out_shift(&pcfg,false,true,24);
    sm_config_set_clkdiv(&pcfg, clock_get_hz(clk_sys) / 8000000.f);
    pio_gpio_init(pio0,pixel);
    pio_sm_set_consecutive_pindirs(pio0,sm,pixel,1,true);
    pio_sm_init(pio0,sm,offset,&pcfg);
    pio_sm_set_enabled(pio0,sm,true);
    pio_sm_put_blocking(pio0,sm,0);
}

// drives the outputs
// a reminder blinks the pixel yellow and a warning flashes red with the buzzer
void indicate(Output output, uint64_t now, bool restart, Feedback feedback) {
    static Output previous = Output::idle;
    static uint64_t start = 0;
    if (restart || previous != output) start = now;
    static uint32_t previous_color = 0;
    uint32_t color = output == Output::yellow && (now-start)%1000 < 500 ? 0xffff0000u : 0;
    // white while a cancel is being sent and magenta when it was refused
    if (feedback == Feedback::pending) color = 0xffffff00u;
    if (feedback == Feedback::rejected) color = 0x00ffff00u;
    // only sends a new colour when it changes
    // waits between colours so the pixel takes each one
    if (previous_color != color) {
        static uint64_t next_write_us = 0;
        busy_wait_until(from_us_since_boot(next_write_us));
        pio_sm_put_blocking(pio0, sm, color);
        previous_color = color;
        next_write_us = time_us_64() + 350;
    }
    previous = output;
    // the warning flashes and beeps three tenths of a second on and off
    bool alert = output == Output::warning && (now-start)%600 < 300;
    gpio_put(red, alert);
    pwm_set_gpio_level(buzzer, alert ? 500 : 0);
}
