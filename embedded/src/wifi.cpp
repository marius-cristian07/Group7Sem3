#include "device.hpp"
#include "pico/cyw43_arch.h"
#include "pico_local.h"

bool wifi_init() {
    if (cyw43_arch_init()) return false;
    cyw43_arch_enable_sta_mode();
    return true;
}
bool wifi_ready(uint64_t now) {
    static uint64_t retry = 0;
    cyw43_arch_poll();
    if (cyw43_tcpip_link_status(&cyw43_state,CYW43_ITF_STA) == CYW43_LINK_UP) return true;
    if (now >= retry && WIFI_SSID[0]) {
        cyw43_arch_wifi_connect_async(WIFI_SSID,WIFI_PASSWORD,CYW43_AUTH_WPA2_AES_PSK);
        retry = now + 15000;
    }
    return false;
}
