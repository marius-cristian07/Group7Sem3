// USB debug-probe exercise for the PicoBricks outputs, loaded into SRAM.
#include "device.hpp"

extern "C" { volatile unsigned bench_presses = 0, bench_output = 0, bench_last_press = 0; }
int main() {
    init_outputs();
    init_button();
    Output mode = Output::yellow;
    uint64_t silence_at = 0;
    for (;;) {
        auto now = millis();
        int press = button_press(now);
        if (press == 1 || press == 2) {
            bench_presses++;
            bench_last_press = press;
            if (mode == Output::idle) mode = Output::yellow;
            else if (mode == Output::yellow && press == 1) {
                mode = Output::warning;
                silence_at = now + 5000;
            } else mode = Output::idle;
        }
        if (mode == Output::warning && now >= silence_at) mode = Output::idle;
        bench_output = static_cast<unsigned>(mode);
        indicate(mode,now);
        sleep_ms(2);
    }
}
