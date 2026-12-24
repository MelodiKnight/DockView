// Runs the module's real logic and networking on a PC, with a scripted console instead of a Switch.
#include <assert.h>
#include <pthread.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "../source/core.h"
#include "../source/net.h"

static uint64_t ms_now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000ull + t.tv_nsec / 1000000; }

static void checks(void) {
    Core c = {0}; Reading r = {.battery = 50}; char j[JSON_MAX], n[NAME_LEN];
    r.pads[0].kind = Pad_Pro;
    core_update(&c, &r, 10); core_json(&c, 10, j, sizeof j); assert(strstr(j, "\"connected\""));   // present at start
    r.pads[1].kind = Pad_Left;
    core_update(&c, &r, 1000); core_json(&c, 1000, j, sizeof j); assert(strstr(j, "\"connecting\""));
    core_json(&c, 1000 + PAIR_MS, j, sizeof j); assert(!strstr(j, "\"connecting\""));
    uint32_t id = c.pads[1].id;
    r.pads[1].kind = Pad_None; core_update(&c, &r, 1100); assert(c.pads[1].raw.kind == Pad_Left);   // blip ignored
    r.pads[1].kind = Pad_Left; core_update(&c, &r, 1200); assert(c.pads[1].id == id);
    r.pads[1].kind = Pad_None; core_update(&c, &r, 1700); assert(c.pads[1].raw.kind == Pad_None);
    c.game_count = 3;
    core_move(&c, -1, 0); assert(c.selected == 0);
    for (int i = 0; i < 5; i++) core_move(&c, 1, 0);
    assert(c.selected == 2);
    core_move(&c, 0, 1); core_move(&c, -1, 0); assert(c.selected == 2);                             // bottom row
    { Core d; memset(&d, 0, sizeof d); Reading q; memset(&q, 0, sizeof q); q.docked = true; core_update(&d, &q, 0); uint32_t k = d.docks;
      q.docked = false; core_update(&d, &q, 500); assert(d.now.docked); q.docked = true; core_update(&d, &q, 750); assert(d.docks == k);   // glitch
      q.docked = false; core_update(&d, &q, 1000); core_update(&d, &q, 1900); assert(!d.now.docked);
      q.docked = true; core_update(&d, &q, 3000); assert(d.docks == k + 1); }
    r.app_running = r.app_focused = true; core_update(&c, &r, 1800); assert(!strcmp(core_screen(&c), "game"));
    core_move(&c, -1, 0); assert(c.selected == 2);                                                  // in-game presses
    r.app_focused = false; core_update(&c, &r, 1900); assert(!strcmp(core_screen(&c), "home") && c.selected == 0);
    assert(!strstr(j, "\"go\"")); r.go = true; core_update(&c, &r, 1950); core_json(&c, 1950, j, sizeof j); assert(strstr(j, "\"go\":true"));
    assert(core_go("1766500000\nlive\nSilksong\n\n-256\n") == 1 && core_go("1766500000\nidle\nThe console is asleep\n") == 1);
    assert(!core_go("1\nlogin\nx\n") && !core_go("1\nerror\nx\n") && !core_go("1\noff\nx\n") && core_go("") < 0 && core_go("17665") < 0 && core_go("1\nli") < 0);
    core_name(n, "\x01\x9f\xff", 3, 0xAB); assert(!strcmp(n, "Game 00000000000000AB"));
    core_name(n, NULL, 0, 1); assert(!strncmp(n, "Game ", 5));
    char big[513]; for (int i = 0; i < 512; i += 2) memcpy(big + i, "é", 2);
    big[512] = 0; core_name(n, big, 512, 1); assert(strlen(n) == 126);
    c.game_count = MAX_GAMES; for (int i = 0; i < MAX_GAMES; i++) { memset(c.games[i], '"', NAME_LEN - 1); c.games[i][NAME_LEN - 1] = 0; }
    assert(core_json(&c, 2000, j, sizeof j) > 0); assert(core_json(&c, 2000, j, 100) == 0);
    puts("logic ok"); fflush(stdout);
}

static uint8_t jpeg[600000]; static size_t jpeg_len;
static size_t grab(uint8_t *out, size_t size) { nanosleep(&(struct timespec){0, 30000000}, NULL); if (jpeg_len > size) return 0; memcpy(out, jpeg, jpeg_len); return jpeg_len; }
static size_t tone(const uint8_t **d) { static int16_t v[1920]; static int t; nanosleep(&(struct timespec){0, 20000000}, NULL); for (int i = 0; i < 960; i++, t++) v[2*i] = v[2*i+1] = (t / 50 % 2) ? 300 : -300; *d = (uint8_t *)v; return sizeof v; }
static void quiet(void) {}
static void *sound_main(void *key) { for (;;) sound_step(key, tone, quiet); return NULL; }
static void *screen_main(void *key) { static uint8_t buf[2][600004]; for (;;) screen_step(key, grab, buf[0], buf[1], sizeof buf[0]); return NULL; }
static size_t icon(uint64_t id, const uint8_t **d) { *d = jpeg; return id == 2 ? jpeg_len : 0; }
static void *icon_main(void *key) { for (;;) icon_step(key, icon, quiet); return NULL; }
static void *send_main(void *a) { (void)a; for (;;) screen_send_step(); return NULL; }

int main(int argc, char **argv) {
    checks();
    if (argc > 2) {             // host KEY picture.jpg
        FILE *f = fopen(argv[2], "rb"); assert(f); jpeg_len = fread(jpeg, 1, sizeof jpeg, f); fclose(f);
        pthread_t t; pthread_create(&t, NULL, screen_main, argv[1]); pthread_create(&t, NULL, send_main, NULL); pthread_create(&t, NULL, sound_main, argv[1]); pthread_create(&t, NULL, icon_main, argv[1]);
    }
    static Core c; static char j[JSON_MAX];
    const char *names[] = {"Pokémon \"Test\"", "Back\\slash", "ゲーム"};
    c.game_count = 3;
    for (int i = 0; i < 3; i++) { c.game_ids[i] = i + 1; core_name(c.games[i], names[i], 512, i + 1); }
    uint64_t t0 = ms_now(), beat = 0;
    for (;;) {
        uint64_t ms = ms_now(), t = ms - t0;
        if (t > 9000) break;
        Reading r = {.battery = 64, .charging = true, .docked = t > 1000 && t < 7500, .app_id = 2,
                     .app_running = t > 5000, .app_focused = t < 6500, .controllers_open = t > 2500 && t < 5000};
        if (t > 3000) r.pads[0] = (RawPad){Pad_Pair, {0xFF0000FF, 0xFF00FF00}};
        core_update(&c, &r, ms);
        net_poll();
        size_t n = core_json(&c, ms, j, sizeof j);
        if (net_new_client() || ms >= beat) { net_send(j, n); beat = ms + 200; }
        nanosleep(&(struct timespec){0, 50000000}, NULL);
    }
    net_reset();
}
