#pragma once
#include <cstdint>
#include "pico/stdlib.h"

enum class Output { idle, yellow, warning };
struct Event {
    char id[37]{};
    Output output = Output::idle;
    uint64_t deadline = 0;
};
inline uint64_t millis() { return time_us_64() / 1000; }
void init_outputs();
enum class Feedback { none, pending, rejected };
void indicate(Output output, uint64_t now, bool restart = false, Feedback feedback = Feedback::none);
void init_button();
int button_press(uint64_t now); // 3 on debounced press, 1 short or 2 long on release
