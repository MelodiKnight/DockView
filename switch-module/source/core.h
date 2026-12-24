// What the PC gets told, and how it is worked out. No Switch code here, so it can be tested on a PC.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MAX_PADS 8
#define MAX_GAMES 12
#define NAME_LEN 128
#define JSON_MAX 8192
#define PAIR_MS 1200    // the Switch only reports finished connections, so show "connecting" briefly
#define UNDOCK_MS 1000  // ignore very short undocked readings
#define LOST_MS 400     // ignore very short controller drop-outs

typedef enum { Pad_None, Pad_Pro, Pad_Pair, Pad_Left, Pad_Right } PadKind;

typedef struct { PadKind kind; uint32_t colour[2]; } RawPad;   // colours: red is the lowest byte

typedef struct {        // one reading of the console
    bool docked, charging, dark, app_running, app_focused, controllers_open;
    bool go;            // the DockView Go add-on takes care of Discord
    int battery;
    uint64_t app_id;
    RawPad pads[MAX_PADS];
} Reading;

typedef struct { RawPad raw; uint32_t id; uint64_t since, seen; bool old; } Pad;

typedef struct {
    Reading now;
    bool started;
    uint32_t docks;                     // changes with every real docking, so a lost connection never looks like one
    uint64_t docked_ms;
    Pad pads[MAX_PADS];
    uint32_t next_id;
    int selected, row;                  // row: -1 user icon, 0 games, 1 bottom buttons
    int game_count;
    uint64_t game_ids[MAX_GAMES];
    char games[MAX_GAMES][NAME_LEN];
} Core;

void core_update(Core *c, const Reading *r, uint64_t ms);
void core_move(Core *c, int dx, int dy);            // D-pad or stick press
const char *core_screen(const Core *c);
void core_name(char out[NAME_LEN], const char *in, size_t in_len, uint64_t id); // copy a title, or a fallback if unusable
int core_go(const char *text);
size_t core_json(const Core *c, uint64_t ms, char *out, size_t size);           // one line ending in \n; 0 if it does not fit
