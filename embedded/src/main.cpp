#include "device.hpp"
#include <cstdio>
#include <cstring>

static Event current, pressed;
static char pending_id[37]{}, delivered[37]{};
static const char *pending_action=nullptr;

static void tick() {
    uint64_t now=millis();
    if (current.deadline<=now) current={};
    indicate(current.output,now);
    int press=button_press(now);
    if (press==3) pressed=current;
    if ((press==1 || press==2) && pressed.id[0] && !strcmp(pressed.id,current.id) && !pending_action) {
        if (current.output==Output::yellow) pending_action=press==2?"snooze":"acknowledge";
        if (current.output==Output::warning && press==1) pending_action="cancel";
        if (pending_action) {
            strcpy(pending_id,current.id);
            printf("Unconfirmed %s %s\n",pending_action,pending_id);
        }
    }
}

static int respond(const char *id,const char *action) {
    char body[120];
    snprintf(body,sizeof(body),"{\"event_id\":\"%s\",\"action\":\"%s\"}",id,action);
    return http_request("response",body,tick);
}

int main() {
    stdio_init_all(); init_outputs(); init_button();
    while (!wifi_init()) sleep_ms(1000);
    uint64_t next_poll=0,next_beat=0;
    unsigned backoff=1000;
    for (;;) {
        tick();
        uint64_t start=millis();
        if (!wifi_ready(start) || start<next_poll) { sleep_ms(2); continue; }
        bool ok=true;
        if (pending_action) {
            int status=respond(pending_id,pending_action);
            ok=status==200 || status==409;
            if (ok) {
                printf("%s %s %s\n",status==200?"Confirmed":"Rejected",pending_action,pending_id);
                pending_action=nullptr;
            }
        }
        Event next{};
        if (ok) {
            uint64_t requested=millis();
            ok=http_request("events?first=true",nullptr,tick)==200 && decode_event(next,requested);
            if (ok) current=next;
        }
        tick();
        if (ok && current.id[0] && strcmp(delivered,current.id) && !pending_action) {
            char id[37]; strcpy(id,current.id);
            // Give the WS2812 time to latch the color before reporting delivery.
            sleep_us(100);
            ok=respond(id,"delivered")==200;
            if (ok) { strcpy(delivered,id); printf("Delivered %s\n",id); }
        }
        if (ok && !pending_action && millis()>=next_beat) {
            ok=http_request("heartbeat","{}",tick)==200;
            if (ok) next_beat=start+2000;
        }
        backoff=ok?1000:(backoff<2500?backoff*2:5000);
        next_poll=start+backoff;
    }
}
