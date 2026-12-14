#include <wlr/types/wlr_xdg_output_v1.h>
#include <wlr/types/wlr_output_layout.h>
// Protocols exposed only on the private display. All its clients must be trusted.
#include <wlr/types/wlr_data_control_v1.h>
#include <wlr/types/wlr_virtual_keyboard_v1.h>
#include <wlr/types/wlr_virtual_pointer_v1.h>
#include <wlr/types/wlr_foreign_toplevel_management_v1.h>
#include <wlr/types/wlr_screencopy_v1.h>
#include <wlr/interfaces/wlr_keyboard.h>
#include <string.h>

static struct wlr_seat *seat;
static struct wlr_keyboard fallback;
static struct wlr_foreign_toplevel_manager_v1 *manager;
static struct wlr_screencopy_manager_v1 *copies;
static struct wl_event_source *copy_timer;
static struct wl_protocol_logger *logger;
static struct wl_listener new_keyboard, new_pointer, selection;
static double px, py;
static void pulse(void);

#define LISTEN(signal, listener, func) do { \
    (listener).notify = (func); wl_signal_add(&(signal), &(listener)); \
} while (0)
#define DROP(listener) wl_list_remove(&(listener).link)

#ifdef WINDOW_CAPTURE
#include "window-capture.h"
#endif

struct view {
    uint32_t serial;
#ifdef WINDOW_CAPTURE
    struct window_source source;
#endif
    struct wlr_xdg_toplevel *top;
    struct wlr_foreign_toplevel_handle_v1 *handle;
    struct wl_list link;
    struct wl_listener map, unmap, destroy, title, app, activate, close;
};
static struct wl_list views;
static struct view *active;

static void focus(struct view *v) {
    if (active == v) return;
    if (active && active->handle) {
        wlr_foreign_toplevel_handle_v1_set_activated(active->handle, false);
        wlr_xdg_toplevel_set_activated(active->top, false);
    }
    active = v;
    if (!v) {
        wlr_seat_keyboard_notify_clear_focus(seat);
        return;
    }
    wl_list_remove(&v->link);
    wl_list_insert(&views, &v->link);
    struct wlr_scene_tree *tree = v->top->base->data;
    wlr_scene_node_raise_to_top(&tree->node);
    revision++;
    wlr_xdg_toplevel_set_activated(v->top, true);
    wlr_foreign_toplevel_handle_v1_set_activated(v->handle, true);
    struct wlr_keyboard *kb = wlr_seat_get_keyboard(seat);
    if (!kb) kb = &fallback;
    wlr_seat_keyboard_notify_enter(seat, v->top->base->surface,
                                   kb->keycodes, kb->num_keycodes, &kb->modifiers);
}

static void view_title(struct wl_listener *l, void *data) {
    (void)data;
    struct view *v = wl_container_of(l, v, title);
#ifdef WINDOW_CAPTURE
    window_metadata(&v->source);
#endif
    if (v->handle) wlr_foreign_toplevel_handle_v1_set_title(v->handle,
        v->top->title ? v->top->title : "");
}

static void view_app(struct wl_listener *l, void *data) {
    (void)data;
    struct view *v = wl_container_of(l, v, app);
#ifdef WINDOW_CAPTURE
    window_metadata(&v->source);
#endif
    if (v->handle) wlr_foreign_toplevel_handle_v1_set_app_id(v->handle,
        v->top->app_id ? v->top->app_id : "");
}

static void activate(struct wl_listener *l, void *data) {
    (void)data;
    struct view *v = wl_container_of(l, v, activate);
    focus(v);
}

static void close_view(struct wl_listener *l, void *data) {
    (void)data;
    struct view *v = wl_container_of(l, v, close);
    wlr_xdg_toplevel_send_close(v->top);
}

static void view_map(struct wl_listener *l, void *data) {
    struct view *v = wl_container_of(l, v, map);
    v->handle = wlr_foreign_toplevel_handle_v1_create(manager);
    if (!v->handle) return;
#ifdef WINDOW_CAPTURE
    window_create(&v->source, v->top);
#endif
    wl_list_insert(&views, &v->link);
    LISTEN(v->handle->events.request_activate, v->activate, activate);
    LISTEN(v->handle->events.request_close, v->close, close_view);
    view_title(&v->title, data);
    view_app(&v->app, data);
    wlr_foreign_toplevel_handle_v1_output_enter(v->handle, viewport->output);
    focus(v);
}

static void view_unmap(struct wl_listener *l, void *data) {
    (void)data;
    struct view *v = wl_container_of(l, v, unmap);
    if (!v->handle) return;
#ifdef WINDOW_CAPTURE
    window_destroy(&v->source);
#endif
    DROP(v->activate);
    DROP(v->close);
    wl_list_remove(&v->link);
    wlr_foreign_toplevel_handle_v1_destroy(v->handle);
    v->handle = NULL;
    if (active == v) {
        struct view *next = NULL;
        if (!wl_list_empty(&views)) next = wl_container_of(views.next, next, link);
        focus(next);
    }
}

static void view_destroy(struct wl_listener *l, void *data) {
    struct view *v = wl_container_of(l, v, destroy);
    view_unmap(&v->unmap, data);
    DROP(v->title); DROP(v->app); DROP(v->map); DROP(v->unmap); DROP(v->destroy);
    free(v);
}

static void track_view(struct wlr_xdg_toplevel *top) {
    struct view *v = calloc(1, sizeof(*v));
    if (!v) exit(1);
    v->top = top;
    static uint32_t serial;
    v->serial = ++serial;
    LISTEN(top->events.set_title, v->title, view_title);
    LISTEN(top->events.set_app_id, v->app, view_app);
    LISTEN(top->events.destroy, v->destroy, view_destroy);
    LISTEN(top->base->surface->events.map, v->map, view_map);
    LISTEN(top->base->surface->events.unmap, v->unmap, view_unmap);
}

struct pointer_input {
    struct wl_listener absolute, motion, button, axis, frame, destroy;
};

static void motion(double x, double y, uint32_t time) {
    int w = viewport->output->width, h = viewport->output->height;
    px = x < 0 ? 0 : x >= w ? w - 1 : x;
    py = y < 0 ? 0 : y >= h ? h - 1 : y;
    double sx, sy;
    struct wlr_scene_node *node = wlr_scene_node_at(&scene->tree.node, px, py, &sx, &sy);
    struct wlr_scene_surface *s = node && node->type == WLR_SCENE_NODE_BUFFER ?
        wlr_scene_surface_try_from_buffer(wlr_scene_buffer_from_node(node)) : NULL;
    if (!s) {
        wlr_seat_pointer_notify_clear_focus(seat);
        return;
    }
    wlr_seat_pointer_notify_enter(seat, s->surface, sx, sy);
    wlr_seat_pointer_notify_motion(seat, time, sx, sy);
}

static void absolute_motion(struct wl_listener *l, void *data) {
    (void)l;
    struct wlr_pointer_motion_absolute_event *e = data;
    motion(e->x * viewport->output->width, e->y * viewport->output->height, e->time_msec);
}

static void relative_motion(struct wl_listener *l, void *data) {
    (void)l;
    struct wlr_pointer_motion_event *e = data;
    motion(px + e->delta_x, py + e->delta_y, e->time_msec);
}

static void button(struct wl_listener *l, void *data) {
    (void)l;
    struct wlr_pointer_button_event *e = data;
    if (e->state == WL_POINTER_BUTTON_STATE_PRESSED) {
        motion(px, py, e->time_msec);
        struct view *v;
        wl_list_for_each(v, &views, link) {
            if (v->top->base->surface == seat->pointer_state.focused_surface) {
                focus(v);
                break;
            }
        }
    }
    wlr_seat_pointer_notify_button(seat, e->time_msec, e->button, e->state);
}

static void axis(struct wl_listener *l, void *data) {
    (void)l;
    struct wlr_pointer_axis_event *e = data;
    wlr_seat_pointer_notify_axis(seat, e->time_msec, e->orientation, e->delta,
                                e->delta_discrete, e->source, e->relative_direction);
}

static void frame(struct wl_listener *l, void *data) {
    (void)l; (void)data;
    wlr_seat_pointer_notify_frame(seat);
}

static void pointer_destroy(struct wl_listener *l, void *data) {
    (void)data;
    struct pointer_input *p = wl_container_of(l, p, destroy);
    DROP(p->absolute); DROP(p->motion); DROP(p->button);
    DROP(p->axis); DROP(p->frame); DROP(p->destroy);
    free(p);
}

static void pointer_added(struct wl_listener *l, void *data) {
    (void)l;
    struct wlr_virtual_pointer_v1_new_pointer_event *e = data;
    struct wlr_pointer *dev = &e->new_pointer->pointer;
    struct pointer_input *p = calloc(1, sizeof(*p));
    if (!p) exit(1);
    LISTEN(dev->events.motion_absolute, p->absolute, absolute_motion);
    LISTEN(dev->events.motion, p->motion, relative_motion);
    LISTEN(dev->events.button, p->button, button);
    LISTEN(dev->events.axis, p->axis, axis);
    LISTEN(dev->events.frame, p->frame, frame);
    LISTEN(dev->base.events.destroy, p->destroy, pointer_destroy);
}

struct keyboard_input {
    struct wlr_keyboard *kb;
    struct wl_listener key, mods, destroy;
};

static void key(struct wl_listener *l, void *data) {
    struct keyboard_input *k = wl_container_of(l, k, key);
    struct wlr_keyboard_key_event *e = data;
    wlr_seat_set_keyboard(seat, k->kb);
    wlr_seat_keyboard_notify_key(seat, e->time_msec, e->keycode, e->state);
}

static void mods(struct wl_listener *l, void *data) {
    (void)data;
    struct keyboard_input *k = wl_container_of(l, k, mods);
    wlr_seat_set_keyboard(seat, k->kb);
    wlr_seat_keyboard_notify_modifiers(seat, &k->kb->modifiers);
}

static void keyboard_destroy(struct wl_listener *l, void *data) {
    (void)data;
    struct keyboard_input *k = wl_container_of(l, k, destroy);
    if (wlr_seat_get_keyboard(seat) == k->kb) wlr_seat_set_keyboard(seat, &fallback);
    DROP(k->key); DROP(k->mods); DROP(k->destroy);
    free(k);
}

static void keyboard_added(struct wl_listener *l, void *data) {
    (void)l;
    struct wlr_virtual_keyboard_v1 *device = data;
    struct keyboard_input *k = calloc(1, sizeof(*k));
    if (!k) exit(1);
    k->kb = &device->keyboard;
    LISTEN(k->kb->events.key, k->key, key);
    LISTEN(k->kb->events.modifiers, k->mods, mods);
    LISTEN(k->kb->base.events.destroy, k->destroy, keyboard_destroy);
}

static void select_clipboard(struct wl_listener *l, void *data) {
    (void)l;
    struct wlr_seat_request_set_selection_event *e = data;
    wlr_seat_set_selection(seat, e->source, e->serial);
}

// wlroots schedules a copy on the next output commit. Defer composition
// until after dispatch so the client's buffer and the new scene are ready.
static bool scheduled;
static int copy_output(void *unused) {
    (void)unused;
    scheduled = false;
    struct wlr_screencopy_frame_v1 *f;
    wl_list_for_each(f, &copies->frames, link) {
        if (!f->buffer) continue;
        wlr_damage_ring_add_whole(&viewport->damage_ring);
        struct wlr_output_state state;
        wlr_output_state_init(&state);
        if (wlr_scene_output_build_state(viewport, &state, NULL))
            wlr_output_commit_state(viewport->output, &state);
        wlr_output_state_finish(&state);
        break;
    }
    return 0;
}

static void copy_request(void *data, enum wl_protocol_logger_type type,
                         const struct wl_protocol_logger_message *msg) {
    (void)data;
    if (type != WL_PROTOCOL_LOGGER_REQUEST || scheduled ||
        strcmp(wl_resource_get_class(msg->resource), "zwlr_screencopy_frame_v1") ||
        (strcmp(msg->message->name, "copy") && strcmp(msg->message->name, "copy_with_damage"))) return;
    uint64_t before = callbacks;
    pulse();
    scheduled = true;
    wl_event_source_timer_update(copy_timer, before == callbacks ? 1 : 16);
}

static void desktop_init(void) {
    static const struct wlr_keyboard_impl impl = {.name = "oneframe"};
#ifdef WINDOW_CAPTURE
    window_capture_init();
#endif
    wl_list_init(&views);
    seat = wlr_seat_create(display, "seat0");
    wlr_keyboard_init(&fallback, &impl, "oneframe");
    struct xkb_context *ctx = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    if (!ctx) exit(1);
    struct xkb_keymap *map = xkb_keymap_new_from_names(ctx, NULL, XKB_KEYMAP_COMPILE_NO_FLAGS);
    if (!map || !wlr_keyboard_set_keymap(&fallback, map)) exit(1);
    xkb_keymap_unref(map);
    xkb_context_unref(ctx);
    wlr_seat_set_keyboard(seat, &fallback);
    wlr_seat_set_capabilities(seat, WL_SEAT_CAPABILITY_POINTER | WL_SEAT_CAPABILITY_KEYBOARD);
    LISTEN(seat->events.request_set_selection, selection, select_clipboard);
    wlr_data_control_manager_v1_create(display);
    struct wlr_virtual_keyboard_manager_v1 *km = wlr_virtual_keyboard_manager_v1_create(display);
    struct wlr_virtual_pointer_manager_v1 *pm = wlr_virtual_pointer_manager_v1_create(display);
    LISTEN(km->events.new_virtual_keyboard, new_keyboard, keyboard_added);
    LISTEN(pm->events.new_virtual_pointer, new_pointer, pointer_added);
    manager = wlr_foreign_toplevel_manager_v1_create(display);
    copies = wlr_screencopy_manager_v1_create(display);
    copy_timer = wl_event_loop_add_timer(wl_display_get_event_loop(display), copy_output, NULL);
    logger = wl_display_add_protocol_logger(display, copy_request, NULL);
    if (!manager || !copies || !copy_timer || !logger) exit(1);
}

static void desktop_finish(void) {
#ifdef WINDOW_CAPTURE
    wl_global_destroy(source_manager);
#endif
    wl_protocol_logger_destroy(logger);
    wl_event_source_remove(copy_timer);
    DROP(selection); DROP(new_keyboard); DROP(new_pointer);
    wlr_seat_set_keyboard(seat, NULL);
    wlr_keyboard_finish(&fallback);
}
