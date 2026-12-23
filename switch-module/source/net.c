#include "net.h"
#include <arpa/inet.h>
#include <errno.h>
#include <stdatomic.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#define MAX_CLIENTS 2
#define IDLE_POLLS 60       // about 3 seconds
#ifndef MSG_NOSIGNAL
#define MSG_NOSIGNAL 0
#endif

static void drop(int *fd) { if (*fd >= 0) close(*fd); *fd = -1; }

// Forget a client at once. A normal close keeps unsent data, and its memory, for minutes when the network is gone.
static void drop_client(int *fd) {
    struct linger now = {.l_onoff = 1, .l_linger = 0};
    if (*fd >= 0) setsockopt(*fd, SOL_SOCKET, SO_LINGER, &now, sizeof now);
    drop(fd);
}

static bool nonblocking(int fd) {
    int f = fcntl(fd, F_GETFL, 0);
    return f >= 0 && fcntl(fd, F_SETFL, f | O_NONBLOCK) == 0;
}

static void note(Listener *l, const char *step) { l->where = step; l->problem = errno ? errno : -1; }

void listener_close(Listener *l) { drop(&l->fd); }

static void listen_now(Listener *l) {
    int one = 1;
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET; a.sin_port = htons(l->port); a.sin_addr.s_addr = htonl(INADDR_ANY);
    l->fd = socket(AF_INET, SOCK_STREAM, 0);
    if (l->fd < 0) { note(l, "socket"); return; }
    l->problem = l->failures = l->idle = 0;
    setsockopt(l->fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    if (bind(l->fd, (struct sockaddr *)&a, sizeof a)) { note(l, "bind"); drop(&l->fd); }
    else if (listen(l->fd, 2)) { note(l, "listen"); drop(&l->fd); }
    else if (!nonblocking(l->fd)) { note(l, "non-blocking"); drop(&l->fd); }
}

int listener_accept(Listener *l, bool used) {
    if (l->fd < 0) listen_now(l);
    if (l->fd < 0) return -1;
    struct pollfd p = {.fd = l->fd, .events = POLLIN};
    int fd = -1, ready = poll(&p, 1, 0);
    if (ready == 0) {                               // nobody is connecting
        // The Switch can kill a listener without any error when the network changes, so renew an unused one.
        if (used) l->idle = 0;
        else if (++l->idle >= IDLE_POLLS) { drop(&l->fd); listen_now(l); }
        return -1;
    }
    if (ready < 0) note(l, "poll");
    else if (!(p.revents & POLLIN)) { errno = p.revents; note(l, "listener state"); }
    else {
        struct sockaddr_in from;
        socklen_t len = sizeof from;
        fd = accept(l->fd, (struct sockaddr *)&from, &len);
        if (fd < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            // "Ready" but nobody there, again and again: this is how a killed listener looks on the Switch.
            if (++l->empty < 4) return -1;
            l->empty = 0;
            l->reopened++;
            drop(&l->fd); listen_now(l);
            return -1;
        }
        if (fd < 0 && (errno == ECONNABORTED || errno == EINTR)) return -1;
        if (fd < 0) note(l, "accept");
    }
    if (fd < 0) {
        if (++l->failures >= 20) drop(&l->fd);      // about a second of errors: start again
        return -1;
    }
    l->failures = l->empty = 0;
    if (!nonblocking(fd)) { close(fd); return -1; }
    return fd;
}

// ---- state feed ----
Listener net_listener = LISTENER(NET_PORT);
static int clients[MAX_CLIENTS] = {-1, -1};
static bool fresh;

void net_reset(void) {
    listener_close(&net_listener);
    for (int i = 0; i < MAX_CLIENTS; i++) drop_client(&clients[i]);
}

void net_poll(void) {
    bool used = false;
    for (int i = 0; i < MAX_CLIENTS; i++) used |= clients[i] >= 0;
    int fd = listener_accept(&net_listener, used);
    if (fd < 0) return;
    int slot = 0;
    while (slot < MAX_CLIENTS && clients[slot] >= 0) slot++;
    if (slot == MAX_CLIENTS) {                      // full: the newest replaces the oldest
        drop_client(&clients[0]);
        memmove(clients, clients + 1, sizeof clients - sizeof clients[0]);
        slot = MAX_CLIENTS - 1;
    }
    clients[slot] = fd;
    fresh = true;
}

bool net_new_client(void) { bool f = fresh; fresh = false; return f; }

bool net_send(const char *data, size_t len) {
    bool any = false;
    for (int i = 0; i < MAX_CLIENTS; i++) {
        if (clients[i] < 0) continue;
        // A partial line would corrupt the stream, so a client that cannot keep up is dropped; it reconnects.
        if (send(clients[i], data, len, MSG_NOSIGNAL) == (ssize_t)len) any = true;
        else drop_client(&clients[i]);
    }
    return any;
}

// ---- menu pictures ----
Listener screen_listener = LISTENER(SCREEN_PORT);
static volatile int viewer = -1;
static volatile bool viewer_stale, hearer_stale, icon_stale;
void screen_reset(void) { viewer_stale = hearer_stale = icon_stale = true; }

static bool wait_for(int fd, short what, int ms) {
    struct pollfd p = {.fd = fd, .events = what};
    return poll(&p, 1, ms) > 0 && (p.revents & what);
}

static bool send_all(int fd, const uint8_t *data, size_t len) {
    while (len) {
        ssize_t n = send(fd, data, len, MSG_NOSIGNAL);
        if (n > 0) { data += n; len -= (size_t)n; }
        else if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) { if (!wait_for(fd, POLLOUT, 2000)) return false; }
        else return false;
    }
    return true;
}

static bool read_all(int fd, void *out, size_t len) {
    size_t have = 0;
    while (have < len) {
        if (!wait_for(fd, POLLIN, 1000)) return false;
        ssize_t n = recv(fd, (char *)out + have, len - have, 0);
        if (n <= 0) return false;
        have += (size_t)n;
    }
    return true;
}

static bool knows_key(int fd, const char *key) {
    char got[KEY_LEN];
    if (!read_all(fd, got, KEY_LEN)) return false;
    unsigned char diff = 0;
    for (int i = 0; i < KEY_LEN; i++) diff |= (unsigned char)(got[i] ^ key[i]);
    return diff == 0;
}

// One thread takes pictures while another sends the previous one. Each request byte is good for one picture.
static uint8_t *slot[2];
static atomic_size_t filled[2];                     // bytes waiting to be sent, 0 = free
static atomic_bool quitting, broken;
static int put_at, send_at, credit;

static void drop_viewer(void) {
    quitting = true;
    if (viewer >= 0) shutdown(viewer, SHUT_RDWR);
    while (filled[0] || filled[1]) usleep(1000);    // the sender must be done with this connection
    drop_client((int *)&viewer);
    credit = 0;
    quitting = broken = false;
}

void screen_step(const char key[KEY_LEN], Grab grab, uint8_t *a, uint8_t *b, size_t size) {
    slot[0] = a; slot[1] = b;
    if (broken) drop_viewer();
    if (viewer_stale) { viewer_stale = false; drop_viewer(); listener_close(&screen_listener); }
    int fd = listener_accept(&screen_listener, viewer >= 0);
    if (fd >= 0) {                                  // only someone with the key can replace the current viewer
        if (knows_key(fd, key)) { drop_viewer(); viewer = fd; }
        else drop_client(&fd);
    }
    if (viewer < 0) { usleep(50000); return; }
    if (wait_for(viewer, POLLIN, credit ? 0 : 50)) {
        uint8_t ask[16];
        ssize_t n = recv(viewer, ask, sizeof ask, 0);
        if (n <= 0) { drop_viewer(); return; }
        credit = credit + n > 2 ? 2 : credit + (int)n;
    }
    if (!credit) return;
    for (int i = 0; filled[put_at]; i++) { if (i == 50) return; usleep(1000); }
    uint8_t *buf = slot[put_at];
    size_t n = grab(buf + 4, size - 4);
    for (int i = 0; i < 4; i++) buf[i] = (uint8_t)(n >> (8 * i));
    credit--;
    filled[put_at] = n + 4;
    put_at ^= 1;
}

void screen_send_step(void) {
    size_t n = filled[send_at];
    if (!n) { usleep(viewer >= 0 ? 1000 : 20000); return; }
    if (!quitting && !broken && !send_all(viewer, slot[send_at], n)) broken = true;
    filled[send_at] = 0;
    send_at ^= 1;
}

// ---- menu sound ----
Listener sound_listener = LISTENER(SOUND_PORT);
static int hearer = -1;

void sound_step(const char key[KEY_LEN], size_t (*next)(const uint8_t **data), void (*stop)(void)) {
    if (hearer_stale) { hearer_stale = false; if (hearer >= 0) stop(); drop_client(&hearer); listener_close(&sound_listener); }
    int fd = listener_accept(&sound_listener, hearer >= 0);
    if (fd >= 0) {
        if (knows_key(fd, key)) { drop_client(&hearer); hearer = fd; }
        else drop_client(&fd);
    }
    if (hearer < 0) { usleep(50000); return; }
    const uint8_t *data;
    size_t n = next(&data);
    uint8_t gone;
    ssize_t r = recv(hearer, &gone, 1, 0);           // only to notice that the client left
    bool ok = r > 0 || (r < 0 && (errno == EAGAIN || errno == EWOULDBLOCK));
    if (!ok || (n && !send_all(hearer, data, n))) { drop_client(&hearer); stop(); }
}

// ---- icons ----
Listener icon_listener = LISTENER(ICON_PORT);

void icon_step(const char key[KEY_LEN], size_t (*get)(uint64_t id, const uint8_t **data), void (*done)(void)) {
    if (icon_stale) { icon_stale = false; listener_close(&icon_listener); }
    int fd = listener_accept(&icon_listener, false);
    if (fd < 0) { usleep(50000); return; }
    uint8_t ask[8], size[4];
    if (knows_key(fd, key) && read_all(fd, ask, sizeof ask)) {
        uint64_t id = 0;
        for (int i = 0; i < 8; i++) id |= (uint64_t)ask[i] << (8 * i);
        const uint8_t *data = NULL;
        size_t n = get(id, &data);
        for (int i = 0; i < 4; i++) size[i] = (uint8_t)(n >> (8 * i));
        if (send_all(fd, size, sizeof size) && send_all(fd, data, n)) {
            uint8_t end;                            // wait until the client has it all: dropping it now would lose the rest
            if (wait_for(fd, POLLIN, 3000)) recv(fd, &end, 1, 0);
        }
        done();
    }
    drop_client(&fd);
}
