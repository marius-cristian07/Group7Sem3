#include "device.hpp"
#include "hardware/clocks.h"
#include "hardware/pio.h"
#include "hardware/pwm.h"
#include "pixel.pio.h"

static uint sm;
static constexpr uint red = 7, buzzer = 20, pixel = 6;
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

void indicate(Output output, uint64_t now, bool restart, Feedback feedback) {
    static Output previous = Output::idle;
    static uint64_t start = 0;
    if (restart || previous != output) start = now;
    static uint32_t previous_color = 0;
    uint32_t color = output == Output::yellow && (now-start)%1000 < 500 ? 0xffff0000u : 0;
    if (feedback == Feedback::pending) color = 0xffffff00u;  // white
    if (feedback == Feedback::rejected) color = 0x00ffff00u; // magenta (GRB)
    if (previous_color != color) {
        // One pixel consumes the first 24 bits after a reset. Separate color
        // changes by the 30 us transmission and the WS2812 reset-low interval.
        static uint64_t next_write_us = 0;
        busy_wait_until(from_us_since_boot(next_write_us));
        pio_sm_put_blocking(pio0, sm, color);
        previous_color = color;
        next_write_us = time_us_64() + 350;
    }
    previous = output;
    bool alert = output == Output::warning && (now-start)%600 < 300;
    gpio_put(red, alert);
    pwm_set_gpio_level(buzzer, alert ? 500 : 0);
}
