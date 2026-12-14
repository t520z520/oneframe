#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <drm_fourcc.h>
#include <wlr/types/wlr_buffer.h>
#include <png.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include <wayland-server-core.h>
#include <wlr/backend/headless.h>
#include <wlr/render/allocator.h>
#include <wlr/render/pixman.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_data_device.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_seat.h>
#include <wlr/types/wlr_subcompositor.h>
#include <wlr/types/wlr_xdg_shell.h>
#include <wlr/types/wlr_viewporter.h>

static struct wl_display *display;
static struct wlr_scene *scene;
static struct wlr_scene_output *viewport;
static struct wl_list surfaces;
static uint64_t buffers, captures, callbacks, revision, encodes;
static struct wl_event_source *deadline;
static bool waiting;
#include "desktop.h"

// The controller sends a single outstanding request. Keep dispatching Wayland
// traffic while the application prepares its next buffer.
static int finish_step(void *commit) {
    if (waiting) {
        waiting = false;
        wl_event_source_timer_update(deadline, 0);
        puts(commit ? "{\"updated\":true}" : "{\"updated\":false}");
        fflush(stdout);
    }
    return 0;
}

struct surface {
    struct wlr_surface *wlr;
    struct wl_list link;
    struct wl_listener commit, unmap, destroy;
};

static void committed(struct wl_listener *listener, void *data) {
    (void)listener;
    revision++;
    struct wlr_surface *surface = data;
    struct wlr_xdg_surface *xdg = wlr_xdg_surface_try_from_wlr_surface(surface);
    if (xdg && xdg->initial_commit) {
        wlr_xdg_surface_schedule_configure(xdg);
    }
    if ((surface->current.committed & WLR_SURFACE_STATE_BUFFER) && surface->buffer) {
        buffers++;
        finish_step(surface);
    }
}

static void unmapped(struct wl_listener *listener, void *data) {
    (void)listener;
    (void)data;
    revision++;
}

static void destroyed(struct wl_listener *listener, void *data) {
    (void)data;
    struct surface *s = wl_container_of(listener, s, destroy);
    revision++;
    wl_list_remove(&s->unmap.link);
    wl_list_remove(&s->link);
    wl_list_remove(&s->commit.link);
    wl_list_remove(&s->destroy.link);
    free(s);
}

static void created(struct wl_listener *listener, void *data) {
    (void)listener;
    struct surface *s = calloc(1, sizeof(*s));
    if (!s) exit(1);
    s->wlr = data;
    s->unmap.notify = unmapped;
    wl_signal_add(&s->wlr->events.unmap, &s->unmap);
    s->commit.notify = committed;
    s->destroy.notify = destroyed;
    wl_signal_add(&s->wlr->events.commit, &s->commit);
    wl_signal_add(&s->wlr->events.destroy, &s->destroy);
    wl_list_insert(&surfaces, &s->link);
}

static void toplevel(struct wl_listener *listener, void *data) {
    (void)listener;
    struct wlr_xdg_toplevel *top = data;
    top->base->data = wlr_scene_xdg_surface_create(&scene->tree, top->base);
    if (top->base->data) track_view(top);
}

static void popup(struct wl_listener *listener, void *data) {
    (void)listener;
    struct wlr_xdg_popup *pop = data;
    struct wlr_xdg_surface *parent = pop->parent ?
        wlr_xdg_surface_try_from_wlr_surface(pop->parent) : NULL;
    if (parent && parent->data)
        pop->base->data = wlr_scene_xdg_surface_create(parent->data, pop->base);
}

// Release exactly the callbacks pending at this instant. Clients may queue
// another batch as soon as we return to the Wayland event loop.
static void pulse(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    struct surface *s;
    wl_list_for_each(s, &surfaces, link) {
        if (!s->wlr->mapped) continue;
        callbacks += wl_list_length(&s->wlr->current.frame_callback_list);
        wlr_surface_send_frame_done(s->wlr, &now);
    }
}

static void reply(size_t bytes) {
    int mapped = 0, pending = 0;
    struct surface *s;
    wl_list_for_each(s, &surfaces, link) {
        if (!s->wlr->mapped) continue;
        mapped++;
        pending += wl_list_length(&s->wlr->current.frame_callback_list);
    }
    printf("{\"mapped\":%d,\"pending\":%d,\"callbacks\":%"PRIu64
           ",\"buffers\":%"PRIu64",\"captures\":%"PRIu64",\"encodes\":%"PRIu64",\"revision\":%"PRIu64",\"bytes\":%zu}\n",
           mapped, pending, callbacks, buffers, captures, encodes, revision, bytes);
}

// The backend's periodic frame events never call this function.
static void capture(void) {
    static uint64_t encoded_revision;
    if (encodes && revision == encoded_revision) {
        captures++;
        reply(0); // Controller still has the last PNG.
        return;
    }
    struct wlr_output_state state;
    wlr_output_state_init(&state);
    wlr_damage_ring_add_whole(&viewport->damage_ring);
    if (!wlr_scene_output_build_state(viewport, &state, NULL) || !state.buffer)
        goto done;
    void *pixels;
    uint32_t format;
    size_t stride;
    if (!wlr_buffer_begin_data_ptr_access(state.buffer,
            WLR_BUFFER_DATA_PTR_ACCESS_READ, &pixels, &format, &stride)) goto done;
    png_image image = { .version = PNG_IMAGE_VERSION,
        .width = state.buffer->width, .height = state.buffer->height,
        .flags = PNG_IMAGE_FLAG_FAST, .format = PNG_FORMAT_BGRA };
    png_alloc_size_t size = PNG_IMAGE_PNG_SIZE_MAX(image);
    void *png = malloc(size);
    if (png && (format == DRM_FORMAT_XRGB8888 || format == DRM_FORMAT_ARGB8888) &&
        png_image_write_to_memory(&image, png, &size, 0, pixels, stride, NULL)) {
        captures++;
        encodes++;
        encoded_revision = revision;
        reply(size);
        fwrite(png, 1, size, stdout);
    } else {
        size = 0;
    }
    free(png);
    png_image_free(&image);
    wlr_buffer_end_data_ptr_access(state.buffer);
    wlr_output_state_finish(&state);
    if (!size) puts("{\"error\":\"PNG encoding failed\"}");
    return;
done:
    wlr_output_state_finish(&state);
    puts("{\"error\":\"Composition failed\"}");
}

static int command(int fd, uint32_t mask, void *data) {
    (void)mask;
    (void)data;
    char op;
    if (read(fd, &op, 1) != 1 || op == 'q') {
        wl_display_terminate(display);
        return 0;
    }
    if (op == 'p') {
        // The entire five-byte request is an atomic pipe write from the SDK.
        uint32_t ms;
        if (read(fd, &ms, sizeof(ms)) != sizeof(ms) || ms > INT32_MAX) {
            wl_display_terminate(display);
            return 0;
        }
        uint64_t prior = callbacks;
        pulse();
        waiting = true;
        if (!ms || callbacks == prior || wl_event_source_timer_update(deadline, ms) < 0)
            finish_step(NULL);
        return 0;
    }
    if (op == 'k') {
        // A complete key stroke on the seat's stable keymap. Never leave a
        // modifier pressed if the remote viewer disappears between messages.
        uint32_t args[3]; // Unicode scalar, XKB keysym (special keys), modifiers
        if (read(fd, args, sizeof(args)) != sizeof(args)) return 0;
        xkb_keysym_t sym = args[1] ? args[1] : xkb_utf32_to_keysym(args[0]);
        struct xkb_keymap *map = fallback.keymap;
        bool sent = false;
        for (xkb_keycode_t code = 8; code <= xkb_keymap_max_keycode(map) && !sent; code++) {
            for (uint32_t level = 0; level < 2; level++) {
                const xkb_keysym_t *symbols;
                if (xkb_keymap_key_get_syms_by_level(map, code, 0, level, &symbols) != 1
                        || symbols[0] != sym) continue;
                struct timespec now;
                clock_gettime(CLOCK_MONOTONIC, &now);
                uint32_t ms = now.tv_sec * 1000ULL + now.tv_nsec / 1000000;
                struct wlr_keyboard_modifiers mods = {0};
                const char *names[] = {XKB_MOD_NAME_SHIFT, XKB_MOD_NAME_CTRL,
                                       XKB_MOD_NAME_ALT, XKB_MOD_NAME_LOGO};
                for (unsigned i = 0; i < 4; i++) {
                    xkb_mod_index_t idx = xkb_keymap_mod_get_index(map, names[i]);
                    if (idx < 32 && ((args[2] | level) & (1u << i))) mods.depressed |= 1u << idx;
                }
                wlr_seat_set_keyboard(seat, &fallback);
                wlr_seat_keyboard_notify_modifiers(seat, &mods);
                wlr_seat_keyboard_notify_key(seat, ms, code - 8, WL_KEYBOARD_KEY_STATE_PRESSED);
                wlr_seat_keyboard_notify_key(seat, ms, code - 8, WL_KEYBOARD_KEY_STATE_RELEASED);
                wlr_seat_keyboard_notify_modifiers(seat, &fallback.modifiers);
                sent = true;
                break;
            }
        }
        puts(sent ? "{\"sent\":true}" : "{\"sent\":false}");
        fflush(stdout);
        return 0;
    }
    if (op == 'm') {
        int32_t args[5]; // x, y, button (1..3), state, wheel orientation
        if (read(fd, args, sizeof(args)) != sizeof(args)) return 0;
        struct timespec now;
        clock_gettime(CLOCK_MONOTONIC, &now);
        uint32_t ms = now.tv_sec * 1000ULL + now.tv_nsec / 1000000;
        motion(args[0], args[1], ms);
        if (args[2] >= 1 && args[2] <= 3) {
            struct wlr_pointer_button_event e = {
                .time_msec = ms, .button = 0x110 + args[2] - 1,
                .state = args[3] ? WL_POINTER_BUTTON_STATE_PRESSED : WL_POINTER_BUTTON_STATE_RELEASED
            };
            button(NULL, &e);
        } else if (args[4] && args[3] >= -100 && args[3] <= 100) {
            struct wlr_pointer_axis_event e = {
                .time_msec = ms, .orientation = args[4] == 1 ?
                    WL_POINTER_AXIS_VERTICAL_SCROLL : WL_POINTER_AXIS_HORIZONTAL_SCROLL,
                .delta = args[3] * 15, .delta_discrete = args[3] * 120,
                .source = WL_POINTER_AXIS_SOURCE_WHEEL,
            };
            axis(NULL, &e);
        }
        frame(NULL, NULL);
        op = 'i';
    }
    if (op == 'f') {
        uint32_t serial;
        if (read(fd, &serial, sizeof(serial)) != sizeof(serial)) return 0;
        struct view *v;
        wl_list_for_each(v, &views, link) {
            if (v->serial == serial) {
                focus(v);
                break;
            }
        }
        op = 'i';
    }
    if (op == 'i') {
        printf("{\"width\":%d,\"height\":%d,\"x\":%d,\"y\":%d,\"views\":[", viewport->output->width, viewport->output->height, (int)px, (int)py);
        struct view *v;
        bool first = true;
        wl_list_for_each(v, &views, link) {
            pid_t pid;
            wl_client_get_credentials(wl_resource_get_client(v->top->base->resource), &pid, NULL, NULL);
            printf("%s{\"id\":%u,\"pid\":%d,\"active\":%s,\"titleHex\":\"", first ? "" : ",",
                   v->serial, (int)pid, v == active ? "true" : "false");
            const unsigned char *title = (const unsigned char *)v->top->title;
            if (title) for (int i = 0; title[i] && i < 4096; i++) printf("%02x", title[i]);
            printf("\"");
#ifdef WINDOW_CAPTURE
            if (v->source.handle) printf(",\"identifier\":\"%s\"", v->source.handle->identifier);
#endif
            printf("}");
            first = false;
        }
        puts("]}");
    } else if (op == 'c') capture();
    else reply(0);
    fflush(stdout);
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    int width = atoi(argv[1]), height = atoi(argv[2]);
    if (width < 1 || height < 1 || width > 4096 || height > 4096) return 2;
    wl_list_init(&surfaces);
    display = wl_display_create();
    if (!display) return 1;
    struct wl_event_loop *loop = wl_display_get_event_loop(display);
    struct wlr_backend *backend = wlr_headless_backend_create(loop);
    struct wlr_renderer *renderer = wlr_pixman_renderer_create();
    if (!backend || !renderer || !wlr_renderer_init_wl_display(renderer, display)) return 1;
    struct wlr_allocator *allocator = wlr_allocator_autocreate(backend, renderer);
    struct wlr_output *output = wlr_headless_add_output(backend, width, height);
    if (!allocator || !output || !wlr_output_init_render(output, allocator, renderer)) return 1;
    struct wlr_compositor *compositor = wlr_compositor_create(display, 5, renderer);
    wlr_subcompositor_create(display);
    wlr_viewporter_create(display);
    wlr_data_device_manager_create(display);
    desktop_init();
    struct wlr_xdg_shell *shell = wlr_xdg_shell_create(display, 3);
    scene = wlr_scene_create();
    viewport = wlr_scene_output_create(scene, output);
    struct wl_listener on_surface = {.notify = created};
    struct wl_listener on_top = {.notify = toplevel};
    struct wl_listener on_popup = {.notify = popup};
    wl_signal_add(&compositor->events.new_surface, &on_surface);
    wl_signal_add(&shell->events.new_toplevel, &on_top);
    wl_signal_add(&shell->events.new_popup, &on_popup);
    if (!wlr_backend_start(backend)) return 1;
    struct wlr_output_state initial;
    wlr_output_state_init(&initial);
    wlr_output_state_set_enabled(&initial, true);
    if (!wlr_output_commit_state(output, &initial)) return 1;
    wlr_output_state_finish(&initial);
    wlr_output_lock_attach_render(output, true);
    struct wlr_output_layout *layout = wlr_output_layout_create(display);
    wlr_output_layout_add(layout, output, 0, 0);
    wlr_xdg_output_manager_v1_create(display, layout);
    struct wl_event_source *control = wl_event_loop_add_fd(loop, STDIN_FILENO,
        WL_EVENT_READABLE, command, NULL);
    deadline = wl_event_loop_add_timer(loop, finish_step, NULL);
    if (!deadline || !control || wl_display_add_socket(display, "oneframe-0") < 0) return 1;
    reply(0);
    fflush(stdout);
    wl_display_run(display);
    wl_event_source_remove(deadline);
    wl_event_source_remove(control);
    wl_display_destroy_clients(display);
    desktop_finish();
    wlr_output_layout_destroy(layout);
    wl_list_remove(&on_surface.link);
    wl_list_remove(&on_top.link);
    wl_list_remove(&on_popup.link);
    wlr_scene_node_destroy(&scene->tree.node);
    wlr_backend_destroy(backend);
    wlr_allocator_destroy(allocator);
    wlr_renderer_destroy(renderer);
    wl_display_destroy(display);
    return 0;
}
