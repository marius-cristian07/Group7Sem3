#include "device.hpp"
#include "pico/stdio_usb.h"
#include "pico_local.h"
#define JSMN_STRICT
#include "jsmn.h"
#include <cstdio>
#include <cstring>
#include <string_view>

using View = std::string_view;
// the event shown now and the ids of the last press action and delivery
static Event current;
static char pressed_id[37]{}, action_id[37]{}, delivered_id[37]{};
static const char *button_action = "";
static uint64_t rejected_until = 0;

// runs every loop to update the outputs and read the button
// a press only counts for the event that was showing when it started
static void tick() {
    const auto now = millis();
    if (now >= current.deadline) current = {};
    indicate(current.output, now, false, !strcmp(button_action, "cancel") ? Feedback::pending :
             (now < rejected_until ? Feedback::rejected : Feedback::none));
    int press = button_press(now);
    if (press == 3) strcpy(pressed_id, current.id);
    if ((press == 1 || press == 2) && current.id[0] && !strcmp(pressed_id, current.id) && !*button_action) {
        if (current.output == Output::yellow) button_action = press == 2 ? "snooze" : "acknowledge";
        if (current.output == Output::warning && press == 1) button_action = "cancel";
        if (*button_action) strcpy(action_id, current.id);
    }
}

static bool hex(char c) { return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'); }

// checks the id looks like a uuid
static bool valid_id(View id) {
    if (id.size() != 36) return false;
    for (size_t i = 0; i < id.size(); ++i) {
        bool dash = i == 8 || i == 13 || i == 18 || i == 23;
        if (dash ? id[i] != '-' : !hex(id[i])) return false;
    }
    return true;
}

// splits a frame into its strings
// anything but a clean list of strings is refused so bad frames change nothing
static int fields(const char *line, size_t length, View (&out)[5]) {
    jsmn_parser parser;
    jsmn_init(&parser);
    jsmntok_t tokens[6];
    int count = jsmn_parse(&parser, line, length, tokens, 6);
    if (count < 2 || tokens[0].type != JSMN_ARRAY || tokens[0].start != 0 ||
        tokens[0].end != int(length)) return 0;
    int pos = 1;
    for (int i = 1; i < count; ++i) {
        const auto &t = tokens[i];
        if (i > 1 && line[pos++] != ',') return 0;
        if (t.type != JSMN_STRING || t.start != pos + 1) return 0;
        out[i - 1] = View(line + t.start, t.end - t.start);
        pos = t.end + 1;
    }
    return pos == int(length) - 1 ? count - 1 : 0;
}

// handles one frame from the bridge
static void frame(const char *line, size_t length) {
    View f[5];
    int count = fields(line, length, f);
    // commit or reject tells the board the backend got its delivery or press
    if (count == 3 && (f[0] == "commit" || f[0] == "reject") && valid_id(f[1])) {
        if (f[1] == current.id && f[2] == "delivered") strcpy(delivered_id, current.id);
        if (f[1] == action_id && f[2] == button_action) {
            if (f[0] == "reject" && f[2] == "cancel") rejected_until = millis() + 3000;
            button_action = "";
            action_id[0] = 0;
        }
        return;
    }
    // ping and sync carry a nonce the reply must echo
    bool sync = count == 5 && f[0] == "sync";
    if (!sync && !(count == 2 && f[0] == "ping")) return;
    if (f[1].size() != 16) return;
    for (char c : f[1]) if (!hex(c)) return;
    if (sync) {
        Event next{};
        // an event has an id a kind and how many milliseconds it lasts
        if (!f[2].empty()) {
            if (!valid_id(f[2]) || f[4].empty() || f[4].size() > 7) return;
            unsigned ttl = 0;
            for (char c : f[4]) {
                if (c < '0' || c > '9') return;
                ttl = ttl * 10 + unsigned(c - '0');
            }
            if (!ttl || ttl > 3600000) return;
            if (f[3] == "diagnostic_warning" || f[3] == "movement_warning") next.output = Output::warning;
            else if (f[3] == "diagnostic_nudge" || f[3] == "sitting_reminder") next.output = Output::yellow;
            else return;
            memcpy(next.id, f[2].data(), 36);
            next.deadline = millis() + ttl;
        } else if (f[3] != "idle" || f[4] != "0") return;
        bool changed = strcmp(current.id, next.id) != 0;
        if (changed) {
            delivered_id[0] = 0;
            pressed_id[0] = 0;
        }
        current = next;
        indicate(current.output, millis(), changed);
        tick();
        // gives the pixel time to take the colour
        if (changed && current.output == Output::yellow) sleep_us(350);
    }
    // replies with a waiting cancel first then a delivery then any other press
    const char *id = "", *action = "";
    if (!strcmp(button_action, "cancel")) {
        id = action_id;
        action = button_action;
    } else if (sync && current.id[0] && strcmp(current.id, delivered_id)) {
        id = current.id;
        action = "delivered";
    } else if (sync && *button_action) {
        id = action_id;
        action = button_action;
    }
    printf("[\"pico\",\"%.*s\",\"%s\",\"%s\",\"%s\"]\n",
           int(f[1].size()), f[1].data(), DEVICE_ID, id, action);
}

// reads frames from usb serial one line at a time
// without a usb connection the board shows nothing
int main() {
    init_outputs();
    init_button();
    stdio_init_all();
    char line[256];
    size_t used = 0;
    bool discard = false;
    for (;;) {
        tick();
        if (!stdio_usb_connected()) {
            used = 0;
            discard = false;
            current = {};
            delivered_id[0] = pressed_id[0] = 0;
            sleep_ms(2);
            continue;
        }
        int c = getchar_timeout_us(1000);
        if (c < 0) continue;
        if (c == '\n') {
            if (!discard) frame(line, used);
            used = 0;
            discard = false;
        // lines that are too long or have odd characters are dropped
        } else if (used == sizeof(line) || c < 32 || c > 126) {
            discard = true;
        } else if (!discard) {
            line[used++] = char(c);
        }
    }
}
