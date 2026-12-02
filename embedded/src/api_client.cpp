#include "device.hpp"
#include "pico_local.h"
#include "pico/cyw43_arch.h"
#include "lwip/tcp.h"
#include "jsmn.h"
#include <cstdio>
#include <cstring>
#include <cstdlib>

namespace {
char reply[4096], request[1024];
size_t used;
bool done, broken;
tcp_pcb *socket_pcb;

void error(void *,err_t) { socket_pcb=nullptr; broken=true; }
err_t received(void *,tcp_pcb *pcb,pbuf *p,err_t err) {
    if (!p) { done=true; return ERR_OK; }
    if (err || used+p->tot_len >= sizeof(reply)) broken=true;
    else {
        pbuf_copy_partial(p,reply+used,p->tot_len,0);
        used += p->tot_len;
        reply[used]=0;
    }
    tcp_recved(pcb,p->tot_len);
    pbuf_free(p);
    return ERR_OK;
}
err_t connected(void *,tcp_pcb *pcb,err_t err) {
    if (err || tcp_write(pcb,request,strlen(request),TCP_WRITE_FLAG_COPY) || tcp_output(pcb)) broken=true;
    return ERR_OK;
}
}

int http_request(const char *path,const char *body,void (*tick)()) {
    int length=snprintf(request,sizeof(request),
        "%s /api/pico/%s/%s HTTP/1.0\r\nHost: %s\r\nAuthorization: Bearer %s\r\n"
        "Content-Type: application/json\r\nContent-Length: %u\r\nConnection: close\r\n\r\n%s",
        body?"POST":"GET",DEVICE_ID,path,BACKEND_HOST,DEVICE_TOKEN,unsigned(body?strlen(body):0),body?body:"");
    if (length<0 || size_t(length)>=sizeof(request)) return 0;
    ip_addr_t address;
    if (!ipaddr_aton(BACKEND_HOST,&address)) return 0;
    socket_pcb=tcp_new();
    if (!socket_pcb) return 0;
    used=0; reply[0]=0; done=broken=false;
    tcp_err(socket_pcb,error);
    tcp_recv(socket_pcb,received);
    err_t err=tcp_connect(socket_pcb,&address,BACKEND_PORT,connected);
    uint64_t deadline=millis()+1500;
    while (!err && !done && !broken && millis()<deadline) {
        tick(); cyw43_arch_poll(); sleep_ms(1);
    }
    if (socket_pcb) {
        tcp_err(socket_pcb,nullptr); tcp_recv(socket_pcb,nullptr);
        if (!done || tcp_close(socket_pcb)!=ERR_OK) tcp_abort(socket_pcb);
        socket_pcb=nullptr;
    }
    int status=0;
    if (done && !broken) sscanf(reply,"HTTP/%*s %d",&status);
    return status;
}

bool decode_event(Event &event,uint64_t started) {
    const char *separator=strstr(reply,"\r\n\r\n");
    if (!separator) return false;
    const char *json=separator+4;
    jsmn_parser parser; jsmn_init(&parser);
    jsmntok_t fields[80];
    int count=jsmn_parse(&parser,json,strlen(json),fields,80);
    auto matches=[&](int i,const char *s) {
        return fields[i].type==JSMN_STRING && fields[i].end-fields[i].start==int(strlen(s)) &&
               !strncmp(json+fields[i].start,s,strlen(s));
    };
    Event next{};
    bool items=false;
    for (int i=1;i+1<count;i++) {
        const auto &value=fields[i+1];
        if (matches(i,"items") && value.type==JSMN_ARRAY) {
            items=true;
            if (!value.size) { event=next; return true; }
        } else if (matches(i,"event_id") && value.type==JSMN_STRING && value.end-value.start==36) {
            const char *s=json+value.start;
            for (int n=0;n<36;n++) if (!strchr("0123456789abcdef-",s[n])) return false;
            memcpy(next.id,s,36);
        } else if (matches(i,"kind")) {
            if (matches(i+1,"diagnostic_warning")) next.output=Output::warning;
            if (matches(i+1,"diagnostic_nudge")) next.output=Output::yellow;
        } else if (matches(i,"ttl_ms") && value.type==JSMN_PRIMITIVE) {
            long ttl=strtol(json+value.start,nullptr,10);
            if (ttl>=0 && ttl<=3600000) next.deadline=started+ttl;
        }
    }
    if (!items || !next.id[0] || !next.deadline || next.output==Output::idle) return false;
    event=next;
    return true;
}
