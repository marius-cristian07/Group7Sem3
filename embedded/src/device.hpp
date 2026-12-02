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
void indicate(Output output, uint64_t now);
void init_button();
int button_press(uint64_t now); // 3 on debounced press, 1 short or 2 long on release
bool wifi_ready(uint64_t now);
bool wifi_init();
int http_request(const char *path, const char *body, void (*tick)());
bool decode_event(Event &event, uint64_t started);
