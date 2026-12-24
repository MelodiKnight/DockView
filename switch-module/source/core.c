#include "core.h"
#include <inttypes.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

const char *core_screen(const Core *c) {
    if (c->now.controllers_open) return "controllers";
    return c->now.app_running && c->now.app_focused ? "game" : "home";
}

void core_update(Core *c, const Reading *r, uint64_t ms) {
    bool was_game = c->started && !strcmp(core_screen(c), "game");
    bool was_docked = c->started && c->now.docked;
    c->now = *r;
    if (r->docked) { c->docked_ms = ms; if (!was_docked) c->docks++; }
    else if (was_docked && ms - c->docked_ms < UNDOCK_MS) c->now.docked = true;
    if (was_game && !strcmp(core_screen(c), "home")) c->selected = c->row = 0;  // home puts the last game first
    for (int i = 0; i < MAX_PADS; i++) {
        Pad *p = &c->pads[i];
        const RawPad *raw = &r->pads[i];
        if (raw->kind != Pad_None) {
            if (p->raw.kind != raw->kind) {
                p->id = ++c->next_id;
                p->since = ms;
                p->old = !c->started;       // already connected when the module started
            }
            p->raw = *raw;
            p->seen = ms;
        } else if (p->raw.kind != Pad_None && ms - p->seen >= LOST_MS) {
            memset(p, 0, sizeof *p);
        }
    }
    c->started = true;
}

void core_move(Core *c, int dx, int dy) {
    if (strcmp(core_screen(c), "home")) return;
    c->row += dy;
    if (c->row < -1) c->row = -1;
    if (c->row > 1) c->row = 1;
    if (c->row == 0) c->selected += dx;
    if (c->selected >= c->game_count) c->selected = c->game_count - 1;
    if (c->selected < 0) c->selected = 0;
}

// Length of the valid UTF-8 character at s, or 0.
static size_t utf8(const unsigned char *s, size_t left) {
    size_t n = s[0] < 0x80 ? 1 : s[0] >= 0xC2 && s[0] < 0xE0 ? 2 : (s[0] & 0xF0) == 0xE0 ? 3 : s[0] >= 0xF0 && s[0] < 0xF5 ? 4 : 0;
    if (!n || n > left) return 0;
    for (size_t i = 1; i < n; i++) if ((s[i] & 0xC0) != 0x80) return 0;
    if ((s[0] == 0xE0 && s[1] < 0xA0) || (s[0] == 0xED && s[1] > 0x9F) ||
        (s[0] == 0xF0 && s[1] < 0x90) || (s[0] == 0xF4 && s[1] > 0x8F)) return 0;
    return n;
}

void core_name(char out[NAME_LEN], const char *in, size_t in_len, uint64_t id) {
    const unsigned char *s = (const unsigned char *)in;
    size_t len = in ? strnlen(in, in_len) : 0, i = 0;
    bool ok = len > 0;
    while (ok && i < len) {
        size_t n = utf8(s + i, len - i);
        if (!n || s[i] < 0x20) { ok = false; break; }   // compressed or damaged title
        if (i + n >= NAME_LEN) break;
        i += n;
    }
    if (ok) { memcpy(out, in, i); out[i] = 0; }
    else snprintf(out, NAME_LEN, "Game %016" PRIX64, id);
}

typedef struct { char *p; size_t left; bool full; } Out;

static void put(Out *o, const char *fmt, ...) {
    va_list a; va_start(a, fmt);
    int n = vsnprintf(o->p, o->left, fmt, a);
    va_end(a);
    if (n < 0 || (size_t)n >= o->left) { o->full = true; return; }
    o->p += n; o->left -= n;
}

static void put_text(Out *o, const char *s) {
    put(o, "\"");
    for (; *s; s++) {
        if (*s == '"' || *s == '\\') put(o, "\\%c", *s);
        else put(o, "%c", *s);
    }
    put(o, "\"");
}

static void put_colour(Out *o, uint32_t c) {
    put(o, "\"#%02x%02x%02x\"", (unsigned)(c & 255), (unsigned)(c >> 8 & 255), (unsigned)(c >> 16 & 255));
}

// The status file of DockView Go: the time, then live, idle, error, login or off. 1: it takes care of Discord, 0: it doesn't, -1: unreadable
int core_go(const char *text) {
    const char *state = strchr(text, '\n');
    if (!state || !strchr(state + 1, '\n')) return -1;
    return !strncmp(state, "\nlive\n", 6) || !strncmp(state, "\nidle\n", 6);
}

size_t core_json(const Core *c, uint64_t ms, char *out, size_t size) {
    static const char *kinds[] = {"", "pro", "joycon_pair", "joycon_left", "joycon_right"};
    Out o = {out, size, false};
    const char *title = "";
    if (c->now.app_running)
        for (int i = 0; i < c->game_count; i++) if (c->game_ids[i] == c->now.app_id) title = c->games[i];
    put(&o, "{\"docked\":%s,\"docks\":%u,\"screen\":\"%s\",\"battery\":%d,\"charging\":%s,\"theme\":\"%s\",\"selected\":%d,\"title\":",
        c->now.docked ? "true" : "false", (unsigned)c->docks, core_screen(c), c->now.battery, c->now.charging ? "true" : "false", c->now.dark ? "dark" : "light", c->selected);
    put_text(&o, title);
    if (c->now.app_running) put(&o, ",\"app\":\"%016" PRIX64 "\"", c->now.app_id);
    if (c->now.go) put(&o, ",\"go\":true");
    put(&o, ",\"games\":[");
    for (int i = 0; i < c->game_count; i++) { if (i) put(&o, ","); put_text(&o, c->games[i]); }
    put(&o, "],\"controllers\":[");
    bool first = true;
    for (int i = 0; i < MAX_PADS; i++) {
        const Pad *p = &c->pads[i];
        if (p->raw.kind == Pad_None) continue;
        bool ready = p->old || ms - p->since >= PAIR_MS;
        put(&o, "%s{\"id\":%u,\"type\":\"%s\",\"status\":\"%s\",\"player\":%d", first ? "" : ",",
            (unsigned)p->id, kinds[p->raw.kind], ready ? "connected" : "connecting", i + 1);
        if (p->raw.colour[0] || p->raw.colour[1]) {
            put(&o, ",\"colors\":["); put_colour(&o, p->raw.colour[0]);
            put(&o, ","); put_colour(&o, p->raw.colour[1]); put(&o, "]");
        }
        put(&o, "}");
        first = false;
    }
    put(&o, "]}\n");
    return o.full ? 0 : (size_t)(o.p - out);
}
