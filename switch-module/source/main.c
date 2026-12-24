// DockView background module: reports docking, the running game and controllers to the PC app.
// It changes no settings. The only thing it writes is its own log. A PC with the key can ask for a picture of the screen.
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <switch.h>
#include "core.h"
#include "net.h"

#define CONTROLLER_APPLET 0x0100000000001003ULL
#define HEAP_SIZE 0x74000        // mostly for the network
#define LOG_DIR "/config/dockview"
#define LOG_PATH LOG_DIR "/log.txt"
#define KEY_PATH LOG_DIR "/key.txt"
#define GO_ID 0x420000000000D0CDULL
#define PICTURE_SIZE (CAPSSC_JPEG_BUFFER_SIZE + 0x1000)

u32 __nx_applet_type = AppletType_None;
u32 __nx_fs_num_sessions = 1;

void __libnx_initheap(void) {
    static u8 heap[HEAP_SIZE] __attribute__((aligned(0x1000)));
    extern void *fake_heap_start, *fake_heap_end;
    fake_heap_start = heap;
    fake_heap_end = heap + sizeof heap;
}

// libnx 4.12 has no omm wrapper yet; command 0 returns 0 for handheld and 1 for docked.
static Service omm;
static Result read_docked(u8 *out) { return serviceDispatchOut(&omm, 0, *out); }

static bool have_omm, have_psm, have_pm, have_ns, have_pdm, have_hid, have_net, have_set, have_ip;

// Small log on the SD card, started afresh at each boot. Every line is saved at once, so it survives a hang.
static FsFileSystem sd;
static bool have_log;
static s64 log_at;

static void open_log(void) {
    if (R_FAILED(fsInitialize())) return;
    if (R_FAILED(fsOpenSdCardFileSystem(&sd))) { fsExit(); return; }
    fsFsCreateDirectory(&sd, "/config");            // these fail harmlessly if already there
    fsFsCreateDirectory(&sd, LOG_DIR);
    fsFsDeleteFile(&sd, LOG_PATH);
    have_log = R_SUCCEEDED(fsFsCreateFile(&sd, LOG_PATH, 0, 0));
}

static void say(const char *fmt, ...) {
    char line[160];
    if (!have_log || log_at > 16384) return;
    int n = snprintf(line, sizeof line, "%6llu ms  ", (unsigned long long)(armTicksToNs(armGetSystemTick()) / 1000000));
    va_list a; va_start(a, fmt);
    n += vsnprintf(line + n, sizeof line - n - 1, fmt, a);
    va_end(a);
    if (n > (int)sizeof line - 2) n = sizeof line - 2;
    line[n++] = '\n';
    FsFile f;
    if (R_FAILED(fsFsOpenFile(&sd, LOG_PATH, FsOpenMode_Write | FsOpenMode_Append, &f))) return;
    if (R_SUCCEEDED(fsFileWrite(&f, log_at, line, n, FsWriteOption_Flush))) log_at += n;
    fsFileClose(&f);
}

static bool step(const char *name, Result rc) {
    static int failures;
    if (R_SUCCEEDED(rc)) say("%s: ok", name);
    else if (failures++ < 40) say("%s: failed 0x%x", name, rc);
    return R_SUCCEEDED(rc);
}

// Called again until everything is up. The network comes first, so it works even if a later service does not.
static void open_services(void) {
    static const SocketInitConfig cfg = {
        .tcp_tx_buf_size = 0x4000, .tcp_rx_buf_size = 0x800,     // kept small: every connection takes a share
        .udp_tx_buf_size = 0x2400, .udp_rx_buf_size = 0xA500,
        .sb_efficiency = 5, .num_bsd_sessions = 5, .bsd_service_type = BsdServiceType_User,
    };
#define OPEN(flag, name, call) if (!flag) { if (first) say("%s: opening", name); flag = step(name, call); }
    static bool first = true;
    OPEN(have_net, "network", socketInitialize(&cfg));
    if (have_net) net_poll();
    OPEN(have_omm, "docking", smGetService(&omm, "omm"));
    OPEN(have_ip, "address", nifmInitialize(NifmServiceType_User));
    OPEN(have_psm, "battery", psmInitialize());
    OPEN(have_set, "theme", setsysInitialize());
    OPEN(have_pm, "programs", pmdmntInitialize());
    OPEN(have_ns, "games", nsInitialize());
    OPEN(have_pdm, "play log", pdmqryInitialize());
    if (!have_hid) {
        OPEN(have_hid, "controllers", hidInitialize());
        if (have_hid) { padConfigureInput(8, HidNpadStyleSet_NpadStandard); say("controller setup: ok"); }
    }
    first = false;
}

void __appInit(void) {
    svcSleepThread(15000000000LL);                  // let the console finish starting first
    if (R_FAILED(smInitialize())) svcExitProcess();
    if (R_SUCCEEDED(setsysInitialize())) {
        SetSysFirmwareVersion fw;
        if (R_SUCCEEDED(setsysGetFirmwareVersion(&fw))) hosversionSet(MAKEHOSVERSION(fw.major, fw.minor, fw.micro));
        setsysExit();
    }
    open_log();
    say("started");
}

void __appExit(void) {
    net_reset();
    if (have_net) socketExit();
    if (have_hid) hidExit();
    if (have_pdm) pdmqryExit();
    if (have_ns) nsExit();
    if (have_pm) pmdmntExit();
    if (have_psm) psmExit();
    if (have_set) setsysExit();
    if (have_ip) nifmExit();
    if (have_omm) serviceClose(&omm);
    if (have_log) { fsFsClose(&sd); fsExit(); }
    smExit();
}

// ---- menu pictures, on their own thread so they never hold up the state feed ----
static char key[KEY_LEN];
static u8 picture[2][PICTURE_SIZE];                             // one being taken, one being sent
static u8 send_stack[0x4000] __attribute__((aligned(0x1000)));
static u8 screen_stack[0x4000] __attribute__((aligned(0x1000)));
static volatile u32 shot_error, shot_size, shot_ms;             // for the log, written by the main thread

static size_t grab(uint8_t *out, size_t size) {
    static ViLayerStack stack = ViLayerStack_Default;
    u64 n = 0, t = armGetSystemTick();
    Result rc = capsscCaptureJpegScreenShot(&n, out, size, stack, 100000000);
    if (R_FAILED(rc)) {
        shot_error = rc;
        stack = stack == ViLayerStack_Default ? ViLayerStack_Screenshot : ViLayerStack_Default;
        svcSleepThread(100000000);
        return 0;
    }
    if (!shot_size) { shot_ms = armTicksToNs(armGetSystemTick() - t) / 1000000; shot_size = (u32)n; }
    return n <= size ? n : 0;
}

static void screen_main(void *arg) { (void)arg; for (;;) screen_step(key, grab, picture[0], picture[1], PICTURE_SIZE); }
static void send_main(void *arg) { (void)arg; for (;;) screen_send_step(); }

// ---- menu sound: records what the home menu plays. Games are left to SysDVR ----
#define HOME_MENU 0x0100000000001000ULL
#define SOUND_BUFFERS 6
#define SOUND_SIZE 0x1000
static u8 sound_stack[0x4000] __attribute__((aligned(0x1000)));
static u8 samples[SOUND_BUFFERS][SOUND_SIZE] __attribute__((aligned(0x1000)));
static FinalOutputRecorderBuffer sound_buffers[SOUND_BUFFERS];
static AudrecRecorder recorder;
static Event sound_event;
static bool recording;
static volatile u32 sound_error, sound_where, sound_format, sound_peak;     // for the log

static bool sound_ok(u32 where, Result rc) { if (R_FAILED(rc)) { sound_where = where; sound_error = rc; } return R_SUCCEEDED(rc); }

static Result sound_queue(u64 i) {
    armDCacheFlush(samples[i], SOUND_SIZE);
    sound_buffers[i] = (FinalOutputRecorderBuffer){.sample_buffer_ptr = (u64)samples[i], .sample_buffer_capacity = SOUND_SIZE, .data_size = SOUND_SIZE};
    return audrecRecorderAppendFinalOutputRecorderBuffer(&recorder, i + 1, &sound_buffers[i]);
}

static void sound_stop(void) {
    if (!recording) return;
    audrecRecorderStop(&recorder);
    eventClose(&sound_event);
    audrecRecorderClose(&recorder);
    recording = false;
}

static bool sound_start(void) {
    u64 menu = 0;
    FinalOutputRecorderParameter want = {48000, 2};
    FinalOutputRecorderParameterInternal got = {0};
    if (!sound_ok(1, pmdmntGetProcessId(&menu, HOME_MENU))) return false;
    if (!sound_ok(2, audrecOpenFinalOutputRecorder(&recorder, &want, menu, &got))) return false;    // applets are identified by process id
    sound_format = got.sample_rate / 100 * 1000 + got.channel_count * 100 + got.sample_format;
    if (!sound_ok(3, audrecRecorderRegisterBufferEvent(&recorder, &sound_event))) { audrecRecorderClose(&recorder); return false; }
    recording = true;
    bool ok = true;
    for (u64 i = 0; i < SOUND_BUFFERS && ok; i++) ok = sound_ok(4, sound_queue(i));
    if (!ok || !sound_ok(5, audrecRecorderStart(&recorder))) { sound_stop(); return false; }
    return true;
}

static size_t sound_next(const uint8_t **data) {
    static u8 out[SOUND_BUFFERS * SOUND_SIZE];
    size_t n = 0;
    if (!recording && !sound_start()) { svcSleepThread(1000000000); return 0; }
    eventWait(&sound_event, 40000000);
    u64 done[SOUND_BUFFERS] = {0}, count = SOUND_BUFFERS, when = 0;
    if (!sound_ok(6, audrecRecorderGetReleasedFinalOutputRecorderBuffers(&recorder, done, &count, &when))) { sound_stop(); return 0; }
    for (u64 k = 0; k < count && k < SOUND_BUFFERS; k++) {
        if (done[k] < 1 || done[k] > SOUND_BUFFERS) continue;
        u64 i = done[k] - 1;
        const s16 *v = (const s16 *)samples[i];
        for (int j = 0; j < SOUND_SIZE / 2; j++) { u32 p = v[j] < 0 ? -v[j] : v[j]; if (p > sound_peak) sound_peak = p; }
        memcpy(out + n, samples[i], SOUND_SIZE);
        n += SOUND_SIZE;
        sound_queue(i);
    }
    *data = out;
    return n;
}

static void sound_main(void *arg) { (void)arg; for (;;) sound_step(key, sound_next, sound_stop); }

// ---- names and icons of games and homebrew: one buffer, too big to have twice ----
static NsApplicationControlData control;
static Mutex control_lock;
static u8 icon_stack[0x4000] __attribute__((aligned(0x1000)));
static volatile u32 icon_error, icon_size;                      // for the log

static size_t icon_get(uint64_t id, const uint8_t **data) {
    u64 size = 0;
    mutexLock(&control_lock);
    *data = control.icon;
    if (!have_ns) return 0;
    Result rc = nsGetApplicationControlData(NsApplicationControlSource_Storage, id, &control, sizeof control, &size);
    if (R_FAILED(rc)) { icon_error = rc; return 0; }
    if (size <= sizeof control.nacp || size > sizeof control) return 0;
    return icon_size = (u32)(size - sizeof control.nacp);
}

static void icon_done(void) { mutexUnlock(&control_lock); }
static void icon_main(void *arg) { (void)arg; for (;;) icon_step(key, icon_get, icon_done); }

static void start_screen(void) {
    static Thread t, t2, t3, t4;
    FsFile f;
    u64 got = 0;
    if (!have_log || R_FAILED(fsFsOpenFile(&sd, KEY_PATH, FsOpenMode_Read, &f))) { say("menu pictures: off, no key file"); return; }
    fsFileRead(&f, 0, key, KEY_LEN, FsReadOption_None, &got);
    fsFileClose(&f);
    if (got != KEY_LEN) { say("menu pictures: off, bad key file"); return; }
    if (step("icon thread", threadCreate(&t4, icon_main, NULL, icon_stack, sizeof icon_stack, 51, -2))) threadStart(&t4);
    if (!step("menu pictures", capsscInitialize())) return;
    if (!step("sending thread", threadCreate(&t3, send_main, NULL, send_stack, sizeof send_stack, 49, -2)) || R_FAILED(threadStart(&t3))) return;
    if (step("picture thread", threadCreate(&t, screen_main, NULL, screen_stack, sizeof screen_stack, 50, -2))) threadStart(&t);
    if (have_pm && step("menu sound", audrecInitialize()) &&
        step("sound thread", threadCreate(&t2, sound_main, NULL, sound_stack, sizeof sound_stack, 48, -2))) threadStart(&t2);
}

static u64 now_ms(void) { return armTicksToNs(armGetSystemTick()) / 1000000; }

// The play log records when a game gains or loses focus. If it cannot tell us, assume the game is in front.
static bool app_in_front(u64 app) {
    static PdmAppletEvent ev[32];
    s32 total = 0, start = 0, end = 0, n = 0;
    if (!have_pdm || R_FAILED(pdmqryGetAvailablePlayEventRange(&total, &start, &end)) || total <= 0) return true;
    s32 from = end - 31 > start ? end - 31 : start;
    if (R_FAILED(pdmqryQueryAppletEvent(from, true, ev, 32, &n))) return true;
    const PdmAppletEvent *last = NULL;
    for (s32 i = 0; i < n && i < 32; i++)
        if (ev[i].program_id == app && (!last || ev[i].entry_index >= last->entry_index)) last = &ev[i];
    return !last || last->event_type == PdmAppletEventType_InFocus || last->event_type == PdmAppletEventType_Launch;
}

static void read_pads(Reading *r) {
    for (int i = 0; have_hid && i < MAX_PADS; i++) {
        HidNpadIdType id = (HidNpadIdType)(HidNpadIdType_No1 + i);
        HidNpadControllerColor a = {0}, b = {0};
        RawPad *p = &r->pads[i];
        u32 style = hidGetNpadStyleSet(id);
        if (style & HidNpadStyleTag_NpadFullKey) p->kind = Pad_Pro;
        else if (style & HidNpadStyleTag_NpadJoyDual) p->kind = Pad_Pair;
        else if (style & HidNpadStyleTag_NpadJoyLeft) p->kind = Pad_Left;
        else if (style & HidNpadStyleTag_NpadJoyRight) p->kind = Pad_Right;
        else continue;
        if (p->kind == Pad_Pair) {
            if (R_SUCCEEDED(hidGetNpadControllerColorSplit(id, &a, &b))) { p->colour[0] = a.main; p->colour[1] = b.main; }
        } else if (R_SUCCEEDED(hidGetNpadControllerColorSingle(id, &a))) p->colour[0] = p->colour[1] = a.main;
    }
}

// DockView Go sets the Discord status from the console itself. The PC must not do it too, or the game shows twice.
static bool go_active(void) {
    static bool active;
    static int misses;
    static u64 next;
    u64 pid, now = now_ms(), n = 0;
    if (now < next) return active;
    next = now + 2000;
    if (!have_log || !have_pm || R_FAILED(pmdmntGetProcessId(&pid, GO_ID))) return active = false;
    FsFile f;
    char text[64] = "";
    if (R_SUCCEEDED(fsFsOpenFile(&sd, "/config/dockview-go/status", FsOpenMode_Read, &f))) {
        if (R_FAILED(fsFileRead(&f, 0, text, sizeof text - 1, FsReadOption_None, &n))) n = 0;
        fsFileClose(&f);
    }
    text[n] = 0;
    const int says = core_go(text);
    if (says >= 0) { misses = 0; return active = says; }
    if (++misses > 3) active = false;               // it may just be writing the file, so don't give up at once
    return active;
}

static void read_console(Reading *r) {
    memset(r, 0, sizeof *r);
    u8 mode = 0;
    static bool docked;                             // a failed reading does not mean undocked
    if (have_omm && R_SUCCEEDED(read_docked(&mode))) docked = mode == 1;
    r->docked = docked;
    u32 battery = 100;
    PsmChargerType charger = PsmChargerType_Unconnected;
    if (have_psm) { psmGetBatteryChargePercentage(&battery); psmGetChargerType(&charger); }
    r->battery = battery > 100 ? 100 : (int)battery;
    ColorSetId colours;
    if (have_set && R_SUCCEEDED(setsysGetColorSetId(&colours))) r->dark = colours == ColorSetId_Dark;
    r->charging = charger != PsmChargerType_Unconnected;
    u64 pid = 0;
    if (have_pm) {
        if (R_SUCCEEDED(pmdmntGetApplicationProcessId(&pid)) && R_SUCCEEDED(pmdmntGetProgramId(&r->app_id, pid))) {
            r->app_running = true;
            r->app_focused = app_in_front(r->app_id);
        }
        r->controllers_open = R_SUCCEEDED(pmdmntGetProcessId(&pid, CONTROLLER_APPLET));
    }
    r->go = go_active();
    read_pads(r);
}

// Same order as the home menu, as far as the console tells us. Names are only looked up once.
static void read_games(Core *c) {
    static NsApplicationRecord rec[MAX_GAMES];
    static char names[MAX_GAMES][NAME_LEN];
    s32 n = 0;
    if (!have_ns || R_FAILED(nsListApplicationRecord(rec, MAX_GAMES, 0, &n))) return;
    if (n > MAX_GAMES) n = MAX_GAMES;
    if (!mutexTryLock(&control_lock)) return;                    // an icon is being sent: next time
    for (s32 i = 0; i < n; i++) {
        int known = -1;
        for (int k = 0; k < c->game_count; k++) if (c->game_ids[k] == rec[i].application_id) known = k;
        if (known >= 0) { memcpy(names[i], c->games[known], NAME_LEN); continue; }
        const char *title = NULL;
        u64 size = 0;
        NacpLanguageEntry *e = NULL;
        if (R_SUCCEEDED(nsGetApplicationControlData(NsApplicationControlSource_Storage, rec[i].application_id, &control, sizeof control, &size))
            && size >= sizeof(NacpStruct) && R_SUCCEEDED(nacpGetLanguageEntry(&control.nacp, &e)) && e) title = e->name;
        core_name(names[i], title, sizeof e->name, rec[i].application_id);
    }
    mutexUnlock(&control_lock);
    for (s32 i = 0; i < n; i++) { c->game_ids[i] = rec[i].application_id; memcpy(c->games[i], names[i], NAME_LEN); }
    c->game_count = n;
}

int main(void) {
    static Core core;
    static char json[JSON_MAX], sent[JSON_MAX];
    static PadState pad;
    size_t sent_len = 0;
    core.docks = (u32)(armGetSystemTick() & 0xfffff) << 8;           // differs after every restart
    u64 last_loop = now_ms(), next_read = 0, next_games = 0, next_retry = 0, next_beat = 0;
    bool pad_ready = false, screen_started = false;

    for (;;) {
        svcSleepThread(50000000);
        u64 ms = now_ms();
        if (ms - last_loop > 5000) { net_reset(); screen_reset(); }     // the console slept: old connections are dead
        last_loop = ms;
        if (ms >= next_retry) { open_services(); next_retry = ms + 5000; }

        if (have_hid) {
            if (!pad_ready) { padInitializeAny(&pad); pad_ready = true; }
            padUpdate(&pad);
            u64 k = padGetButtonsDown(&pad);
            int dx = !!(k & HidNpadButton_AnyRight) - !!(k & HidNpadButton_AnyLeft);
            int dy = !!(k & HidNpadButton_AnyDown) - !!(k & HidNpadButton_AnyUp);
            if (dx || dy) core_move(&core, dx, dy);
        }
        if (ms >= next_games) { read_games(&core); next_games = ms + 5000; }
        if (ms >= next_read) {
            static Reading r;
            read_console(&r);
            static u32 address;
            u32 ip = 0;
            if (have_ip && R_FAILED(nifmGetCurrentIpAddress(&ip))) ip = 0;
            if (ip && ip != address) {              // Wi-Fi <-> LAN: old connections are dead. No address for a moment is fine
                address = ip;
                say("address %u.%u.%u.%u", ip & 255, ip >> 8 & 255, ip >> 16 & 255, ip >> 24);
                net_reset(); screen_reset();
            }
            core_update(&core, &r, ms);
            next_read = ms + 120;
            static bool was_docked, was_game;
            if (core.now.docked != was_docked) { was_docked = core.now.docked; say(was_docked ? "docked" : "undocked"); }
            if (core.now.app_running != was_game) { was_game = core.now.app_running; say(was_game ? "game started" : "game closed"); }
            static bool told;
            if (!told) { told = true; say("first reading: docked %d, battery %d, game %d, games listed %d", r.docked, r.battery, r.app_running, core.game_count); }
        }
        if (!have_net) continue;
        if (!screen_started) { screen_started = true; start_screen(); }
        static u32 told_error;
        static bool told_size;
        if (shot_error != told_error) { told_error = shot_error; say("picture failed: 0x%x", told_error); }
        static u32 told_sound, told_format;
        static bool told_peak;
        if (sound_error != told_sound) { told_sound = sound_error; say("menu sound step %u failed: 0x%x", sound_where, told_sound); }
        if (sound_format != told_format) { told_format = sound_format; say("menu sound recording, format %u", told_format); }
        if (sound_peak && !told_peak) { told_peak = true; say("menu sound heard, level %u", sound_peak); }
        static u32 told_icon_error;
        static bool told_icon;
        if (icon_error != told_icon_error) { told_icon_error = icon_error; say("icon failed: 0x%x", told_icon_error); }
        if (icon_size && !told_icon) { told_icon = true; say("first icon: %u bytes", icon_size); }
        if (shot_size && !told_size) { told_size = true; say("first picture: %u bytes in %u ms", shot_size, shot_ms); }
        net_poll();
        static int shown = -1;
        int err = net_listener.problem;
        if (err != shown) {
            shown = err;
            if (err) say("network %s failed: %d", net_listener.where, err); else say("listening");
        }
        size_t len = core_json(&core, ms, json, sizeof json);
        if (!len) continue;
        static int dead;
        if (net_listener.reopened != dead) { dead = net_listener.reopened; if (dead <= 20) say("port was dead, reopened (%d)", dead); }
        static int dead2;
        if (screen_listener.reopened != dead2) { dead2 = screen_listener.reopened; if (dead2 <= 20) say("picture port was dead, reopened (%d)", dead2); }
        bool joined = net_new_client();
        if (joined) say("PC connected");
        if (joined || ms >= next_beat || len != sent_len || memcmp(json, sent, len)) {
            net_send(json, len);
            memcpy(sent, json, len);
            sent_len = len;
            next_beat = ms + 1000;
        }
    }
}
