// Small TCP listeners that survive the Switch silently killing them.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#define NET_PORT 6970       // state, send only
#define SCREEN_PORT 6971    // menu pictures, needs the key
#define SOUND_PORT 6972     // menu sound, needs the key
#define ICON_PORT 6973      // icons of games and homebrew, needs the key
#define KEY_LEN 32

typedef struct { int fd, port, idle, failures, problem, reopened; const char *where; int empty; } Listener;
#define LISTENER(p) {.fd = -1, .port = (p), .where = ""}
int listener_accept(Listener *l, bool used);        // a new non-blocking client, or -1. Call about 20 times a second
void listener_close(Listener *l);

extern Listener net_listener;
void net_poll(void);                                // accept clients for the state feed
bool net_send(const char *data, size_t len);        // to everyone; true if anyone is connected
bool net_new_client(void);                          // true once after someone connects
void net_reset(void);                               // drop everything, e.g. after sleep

// Menu pictures: the client sends the key, then one byte per picture it wants. Each answer is a
// little-endian 32-bit size and a JPEG (size 0: no picture). Nothing else a client sends has any effect.
typedef size_t (*Grab)(uint8_t *out, size_t size);
extern Listener screen_listener;
void screen_reset(void);                            // from any thread: drop the viewer, the network changed
// Menu sound: the client sends the key, then gets 48 kHz stereo 16-bit samples as they come.
// next: waits briefly and returns bytes ready in *data, 0 if none. stop: nobody is listening.
extern Listener sound_listener;
void sound_step(const char key[KEY_LEN], size_t (*next)(const uint8_t **data), void (*stop)(void));
void screen_step(const char key[KEY_LEN], Grab grab, uint8_t *a, uint8_t *b, size_t size);
void screen_send_step(void);                         // on its own thread

// Icons: the client sends the key and a little-endian 64-bit program id, and gets a little-endian 32-bit
// size and a JPEG (size 0: no icon). One icon per connection. get: the icon, valid until done is called.
extern Listener icon_listener;
void icon_step(const char key[KEY_LEN], size_t (*get)(uint64_t id, const uint8_t **data), void (*done)(void));
