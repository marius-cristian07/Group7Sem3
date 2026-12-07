#include "device.hpp"

// the button is on pin ten and reads high when pressed
void init_button() {
    gpio_init(10);
    gpio_set_dir(10, GPIO_IN);
    gpio_pull_down(10);
}

// a change must hold for thirty milliseconds to count
// held for a second or more is a long press
int button_press(uint64_t now) {
    static bool raw = false, stable = false;
    static uint64_t edge = 0, pressed = 0;
    bool sample = gpio_get(10);
    if (sample != raw) { raw = sample; edge = now; }
    if (sample == stable || now - edge < 30) return 0;
    stable = sample;
    if (stable) { pressed = edge; return 3; }
    return edge - pressed >= 1000 ? 2 : 1;
}
