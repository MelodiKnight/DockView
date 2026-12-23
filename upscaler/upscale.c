// Enlarges raw video on the graphics card, one frame in, one frame out, nothing held back.
// upscale SHADER IN_W IN_H OUT_W OUT_H video|photo pipe|share
// stdin, per frame: 1 byte slot, 1 byte wishes (1 AI, 2 glow), then yuv420p BT.709 video, or with "photo" 4 bytes size and a JPEG
// stdout: "pipe" sends 1 byte and BGRX pixels. "share" (stdout is a unix socket) first sends the SLOTS shared pictures (struct shared
// plus a DMA-BUF), then 1 byte for every finished frame: the pixels never leave the graphics card.
// 255 instead of the slot means that the JPEG was not usable, and nothing follows. Either way a frame asked for with glow is followed by GW x GH soft BGRX pixels, for the empty edges of the window.
#include <libplacebo/dispatch.h>
#include <libplacebo/log.h>
#include <libplacebo/renderer.h>
#include <libplacebo/shaders/custom.h>
#include <libplacebo/utils/upload.h>
#include <libplacebo/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <turbojpeg.h>
#include <unistd.h>

#define SLOTS 8
#define GW 160
#define GH 90
#define BIGGEST (1u << 20)                          // of a JPEG
struct shared { uint64_t modifier, offset, stride; };

static bool all_in(uint8_t *p, size_t n) { while (n) { ssize_t r = read(0, p, n); if (r <= 0) return false; p += r; n -= (size_t)r; } return true; }
static bool all_out(const uint8_t *p, size_t n) { while (n) { ssize_t r = write(1, p, n); if (r <= 0) return false; p += r; n -= (size_t)r; } return true; }
static int fail(const char *why) { fprintf(stderr, "upscale: %s\n", why); return 1; }

static int w, h, ow, oh, cw, ch;                    // cw, ch: size of the two colour planes
static bool photo;
static pl_vulkan vk;
static pl_gpu gpu;
static pl_renderer r;
static pl_dispatch dp;
static pl_tex tex[3], out[SLOTS], part[2];

static bool draw(const struct pl_render_params *params, const uint8_t *p, pl_tex to) {
    struct pl_frame image = {.num_planes = 3, .repr = {.sys = PL_COLOR_SYSTEM_BT_709, .levels = PL_COLOR_LEVELS_LIMITED}, .color = pl_color_space_bt709};
    if (photo) image.repr = (struct pl_color_repr){.sys = PL_COLOR_SYSTEM_BT_601, .levels = PL_COLOR_LEVELS_FULL};
    for (int i = 0; i < 3; i++) {
        int pw = i ? cw : w, ph = i ? ch : h;
        struct pl_plane_data d = {.type = PL_FMT_UNORM, .width = pw, .height = ph, .component_size = {8}, .component_map = {i}, .pixel_stride = 1, .row_stride = (size_t)pw, .pixels = p};
        if (!pl_upload_plane(gpu, &image.planes[i], &tex[i], &d)) return false;
        p += (size_t)pw * ph;
    }
    pl_frame_set_chroma_location(&image, photo ? PL_CHROMA_CENTER : PL_CHROMA_LEFT);
    struct pl_frame target = {.num_planes = 1, .planes[0] = {.texture = to, .components = 4, .component_mapping = {0, 1, 2, 3}}, .repr = pl_color_repr_rgb, .color = pl_color_space_bt709};
    return pl_render_image(r, &image, &target, params);
}

// The middle of two pictures
static bool mix(pl_tex a, pl_tex b, pl_tex to) {
    pl_shader sh = pl_dispatch_begin(dp);
    struct pl_shader_desc d[2] = {{.desc = {.name = "one", .type = PL_DESC_SAMPLED_TEX}, .binding = {.object = a}}, {.desc = {.name = "two", .type = PL_DESC_SAMPLED_TEX}, .binding = {.object = b}}};
    if (!pl_shader_custom(sh, &(struct pl_custom_shader){.description = "mix", .output = PL_SHADER_SIG_COLOR, .descriptors = d, .num_descriptors = 2,
            .body = "ivec2 at = ivec2(gl_FragCoord.xy); color = 0.5 * (texelFetch(one, at, 0) + texelFetch(two, at, 0));"})) return false;
    return pl_dispatch_finish(dp, pl_dispatch_params(.shader = &sh, .target = to));
}

// Unpacks a JPEG into its three planes, without turning it into RGB first.
static bool unpack(tjhandle tj, const uint8_t *data, size_t size, uint8_t *to) {
    if (tj3DecompressHeader(tj, data, size) || tj3Get(tj, TJPARAM_JPEGWIDTH) != w || tj3Get(tj, TJPARAM_JPEGHEIGHT) != h || tj3Get(tj, TJPARAM_COLORSPACE) != TJCS_YCbCr) return false;
    int sub = tj3Get(tj, TJPARAM_SUBSAMP);
    if (sub != TJSAMP_444 && sub != TJSAMP_422 && sub != TJSAMP_440 && sub != TJSAMP_420) return false;
    cw = sub == TJSAMP_444 || sub == TJSAMP_440 ? w : w / 2; ch = sub == TJSAMP_420 || sub == TJSAMP_440 ? h / 2 : h;       // the Switch sends 440
    uint8_t *planes[3] = {to, to + (size_t)w * h, to + (size_t)w * h + (size_t)cw * ch};
    return !tj3DecompressToYUVPlanes8(tj, data, size, planes, NULL) || tj3GetErrorCode(tj) == TJERR_WARNING;
}

static bool send_slot(const struct shared *s, int fd) {
    char room[CMSG_SPACE(sizeof fd)] = {0};
    struct iovec v = {(void *)s, sizeof *s};
    struct msghdr m = {.msg_iov = &v, .msg_iovlen = 1, .msg_control = room, .msg_controllen = sizeof room};
    struct cmsghdr *c = CMSG_FIRSTHDR(&m);
    c->cmsg_level = SOL_SOCKET; c->cmsg_type = SCM_RIGHTS; c->cmsg_len = CMSG_LEN(sizeof fd);
    memcpy(CMSG_DATA(c), &fd, sizeof fd);
    return sendmsg(1, &m, 0) == (ssize_t)sizeof *s;
}

static void sharpen(uint8_t *restrict to, const uint8_t *restrict a) {
    for (int x = 1; x < w - 1; x++) {
        int16_t v = (int16_t)(2 * a[x] - (a[x - 1] + a[x + 1] + a[x - w] + a[x + w]) / 4);
        to[x] = v < 0 ? 0 : v > 255 ? 255 : (uint8_t)v;
    }
}

static uint8_t clip(int v) { return v < 0 ? 0 : v > 255 ? 255 : (uint8_t)v; }

// A small, very soft copy of the frame, made on the processor. Whole numbers and plain loops, so the compiler can do many pixels at once.
#define EDGE 2
static void blur_line(uint16_t *restrict to, const uint16_t *restrict a, const uint16_t *restrict b, const uint16_t *restrict c, const uint16_t *restrict d, const uint16_t *restrict e) {
    for (int x = 0; x < GW; x++) to[x] = (uint16_t)(((uint32_t)a[x] + b[x] + c[x] + d[x] + e[x]) * 13107u >> 16);        // divided by 5
}
static void soften(const uint8_t *p, uint8_t *res) {
    static uint16_t a[3][GH][GW], b[GH][GW];         // 64 times the value
    for (int i = 0; i < 3; i++) {
        int pw = i ? cw : w, ph = i ? ch : h, sx = pw / GW, sy = ph / GH;
        for (int y = 0; y < GH; y++) {
            const uint8_t *l1 = p + (size_t)(y * sy + sy / 4) * pw, *l2 = p + (size_t)(y * sy + sy * 3 / 4) * pw;
            for (int x = 0; x < GW; x++) { int q = x * sx + sx / 4, z = x * sx + sx * 3 / 4; a[i][y][x] = (uint16_t)((l1[q] + l1[z] + l2[q] + l2[z]) * 16); }
        }
        p += (size_t)pw * ph;
        for (int pass = 0; pass < 2; pass++) {       // two box blurs of 5 are close to a real soft blur
            uint16_t line[GW + 2 * EDGE];
            for (int y = 0; y < GH; y++) {
                memcpy(line + EDGE, a[i][y], sizeof a[i][y]);
                line[0] = line[1] = line[2]; line[GW + 2] = line[GW + 3] = line[GW + 1];
                blur_line(b[y], line, line + 1, line + 2, line + 3, line + 4);
            }
#define ROW(q) b[(q) < 0 ? 0 : (q) >= GH ? GH - 1 : (q)]
            for (int y = 0; y < GH; y++) blur_line(a[i][y], ROW(y - 2), ROW(y - 1), ROW(y), ROW(y + 1), ROW(y + 2));
        }
    }
    const float kl = photo ? 1 : 1.1644f, black = photo ? 0 : 16, rv = photo ? 1.402f : 1.7927f, gu = photo ? .3441f : .2132f, gv = photo ? .7141f : .5329f, bu = photo ? 1.772f : 2.1124f;
    for (int y = 0; y < GH; y++) for (int x = 0; x < GW; x++, res += 4) {
        float l = kl * (a[0][y][x] / 64.f - black), u = a[1][y][x] / 64.f - 128, v = a[2][y][x] / 64.f - 128;
        res[0] = clip((int)(l + bu * u + .5f)); res[1] = clip((int)(l - gu * u - gv * v + .5f)); res[2] = clip((int)(l + rv * v + .5f)); res[3] = 255;
    }
}

int main(int argc, char **argv) {
    if (argc != 8) return fail("wrong arguments");
    photo = !strcmp(argv[6], "photo");
    bool share = !strcmp(argv[7], "share");
    w = atoi(argv[2]); h = atoi(argv[3]); ow = atoi(argv[4]); oh = atoi(argv[5]);
    if (w < 16 || h < 16 || w > 4096 || h > 4096 || ow < 16 || oh < 16 || ow > 4096 || oh > 4096 || w % 2 || h % 2) return fail("bad size");
    FILE *f = fopen(argv[1], "rb");
    if (!f) return fail("no shader");
    static char code[1 << 21];
    size_t len = fread(code, 1, sizeof code, f);
    fclose(f);

    pl_log log = pl_log_create(PL_API_VER, pl_log_params(.log_cb = pl_log_simple, .log_level = PL_LOG_ERR));
    vk = pl_vulkan_create(log, pl_vulkan_params(.allow_software = false));
    if (!vk) return fail("no graphics card");
    gpu = vk->gpu;
    r = pl_renderer_create(log, gpu);
    dp = pl_dispatch_create(log, gpu);
    const struct pl_hook *hook = pl_mpv_user_shader_parse(gpu, code, len);
    pl_fmt fmt = pl_find_named_fmt(gpu, "bgra8");
    if (!r || !dp || !hook || !fmt) return fail("shader or format not usable");
    if (share && !(gpu->export_caps.tex & PL_HANDLE_DMA_BUF)) return fail("cannot share pictures");
    for (int i = 0; i < 2; i++) if (!(part[i] = pl_tex_create(gpu, pl_tex_params(.w = ow, .h = oh, .format = fmt, .renderable = true, .sampleable = true)))) return fail("no output picture");
    for (int i = 0; i < (share ? SLOTS : 1); i++) {
        out[i] = pl_tex_create(gpu, pl_tex_params(.w = ow, .h = oh, .format = fmt, .renderable = true, .host_readable = !share, .export_handle = share ? PL_HANDLE_DMA_BUF : 0));
        if (!out[i]) return fail("no output picture");
        if (!share) break;
        const struct pl_shared_mem *m = &out[i]->shared_mem;
        if (!send_slot(&(struct shared){m->drm_format_mod, m->offset, m->stride_w}, m->handle.fd)) return fail("nobody there");
    }
    PFN_vkWaitSemaphores wait = (PFN_vkWaitSemaphores)vk->get_proc_addr(vk->instance, "vkWaitSemaphores");
    VkSemaphore sem = pl_vulkan_sem_create(gpu, pl_vulkan_sem_params(.type = VK_SEMAPHORE_TYPE_TIMELINE));
    if (!wait || !sem) return fail("no way to wait");
    uint64_t count = 0;
    bool held[SLOTS] = {0};

    size_t pixels = (size_t)w * h, in_size = pixels * 3 / 2, out_size = (size_t)ow * oh * 4;
    uint8_t *in = malloc(pixels * 3), *res = malloc(out_size), *second = malloc(pixels * 3), *jpeg = malloc(BIGGEST), ask[2];
    tjhandle tj = tj3Init(TJINIT_DECOMPRESS);
    if (!in || !res || !second || !jpeg || !tj) return fail("no memory");
    cw = w / 2; ch = h / 2;
    struct pl_render_params params = pl_render_default_params;
    params.upscaler = &pl_filter_ewa_lanczossharp;
    params.hooks = &hook;
    params.dither_params = NULL;

    while (all_in(ask, 2)) {
        if (photo) {
            uint32_t size;
            if (!all_in((uint8_t *)&size, 4) || size > BIGGEST || !all_in(jpeg, size)) break;
            if (!unpack(tj, jpeg, size, in)) { ask[0] = 255; if (!all_out(ask, 1)) break; continue; }
        } else if (!all_in(in, in_size)) break;
        int slot = share ? ask[0] % SLOTS : 0;
        bool ai = ask[1] & 1, glow = ask[1] & 2;
        static uint8_t soft[GW * GH * 4];
        pl_tex to = out[slot];
        if (held[slot]) pl_vulkan_release_ex(gpu, pl_vulkan_release_params(.tex = to, .layout = VK_IMAGE_LAYOUT_GENERAL, .qf = VK_QUEUE_FAMILY_EXTERNAL));
        held[slot] = false;
        if (glow) soften(in, soft);
        params.num_hooks = ai;
        if ((ai || !photo) && !draw(&params, in, photo ? part[0] : to)) return fail("drawing failed");
        if (photo) {
            // Clean pictures lose fine texture to the AI, so mix in an equal part of a sharpened normal enlargement.
            memcpy(second, in, pixels + 2 * (size_t)cw * ch);
            for (int y = 1; y < h - 1; y++) sharpen(second + (size_t)y * w, in + (size_t)y * w);
            params.num_hooks = 0;
            if (!draw(&params, second, ai ? part[1] : to) || (ai && !mix(part[0], part[1], to))) return fail("drawing failed");
        }
        if (share) {
            // Hand the picture over, and only say so once it is really finished.
            count++;
            if (!pl_vulkan_hold_ex(gpu, pl_vulkan_hold_params(.tex = to, .layout = VK_IMAGE_LAYOUT_GENERAL, .qf = VK_QUEUE_FAMILY_EXTERNAL, .semaphore = {sem, count}))) return fail("sharing failed");
            held[slot] = true;
            pl_gpu_flush(gpu);
            if (wait(vk->device, &(VkSemaphoreWaitInfo){.sType = VK_STRUCTURE_TYPE_SEMAPHORE_WAIT_INFO, .semaphoreCount = 1, .pSemaphores = &sem, .pValues = &count}, 2000000000) != VK_SUCCESS) return fail("graphics card stuck");
            if (!all_out(ask, 1)) break;
        } else if (!pl_tex_download(gpu, pl_tex_transfer_params(.tex = to, .ptr = res)) || !all_out(ask, 1) || !all_out(res, out_size)) break;
        if (glow && !all_out(soft, sizeof soft)) break;
    }
    return 0;                                       // the system frees everything
}
