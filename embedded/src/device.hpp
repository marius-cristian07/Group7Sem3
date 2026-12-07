#pragma once
#include <cstdint>
#include "pico/stdlib.h"

// what the board shows nothing a yellow reminder or a red warning
enum class Output { idle, yellow, warning };
// the event the board shows now with its id and when it runs out
struct Event {
    char id[37]{};
    Output output = Output::idle;
    uint64_t deadline = 0;
};
// milliseconds since the board started
inline uint64_t millis() { return time_us_64() / 1000; }
void init_outputs();
// extra pixel colours while a cancel is being sent or after it was refused
enum class Feedback { none, pending, rejected };
void indicate(Output output, uint64_t now, bool restart = false, Feedback feedback = Feedback::none);
void init_button();
// returns three when pressed then one for a short or two for a long release
int button_press(uint64_t now);
