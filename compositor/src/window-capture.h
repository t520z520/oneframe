// Per-window capture for clients that address a window by its ext identifier.
// Render only this window's surface tree, even if a different window is on top.
#include <wlr/util/transform.h>
#include <wlr/types/wlr_ext_foreign_toplevel_list_v1.h>
#include <wlr/types/wlr_ext_image_copy_capture_v1.h>
#include <wlr/interfaces/wlr_ext_image_capture_source_v1.h>
#include <wlr/render/pass.h>
#include "ext-image-capture-source-v1-protocol.h"

static struct wlr_ext_foreign_toplevel_list_v1 *window_list;
static struct wl_global *source_manager;

struct window_source {
    struct wlr_ext_image_capture_source_v1 base;
    struct wlr_ext_foreign_toplevel_handle_v1 *handle;
    struct wlr_xdg_toplevel *top;
    struct wl_event_source *timer;
    struct wl_listener commit;
};

static void source_commit(struct wl_listener *listener, void *data) {
    struct window_source *source = wl_container_of(listener, source, commit);
    struct wlr_surface *surface = data;
    uint32_t w = surface->current.width, h = surface->current.height;
    if (!w || !h || (w == source->base.width && h == source->base.height)) return;
    source->base.width = w;
    source->base.height = h;
    wl_signal_emit_mutable(&source->base.events.constraints_update, NULL);
}

static int window_frame(void *data) {
    struct window_source *source = data;
    pixman_region32_t damage;
    pixman_region32_init_rect(&damage, 0, 0, source->base.width, source->base.height);
    struct wlr_ext_image_capture_source_v1_frame_event event = { .damage = &damage };
    wl_signal_emit_mutable(&source->base.events.frame, &event);
    pixman_region32_fini(&damage);
    return 0;
}

static void request_window_frame(struct wlr_ext_image_capture_source_v1 *base) {
    struct window_source *source = wl_container_of(base, source, base);
    uint64_t before = callbacks;
    pulse();
    wl_event_source_timer_update(source->timer, before == callbacks ? 1 : 16);
}

static void draw_surface(struct wlr_surface *s, int x, int y, void *pass) {
    struct wlr_texture *texture = wlr_surface_get_texture(s);
    if (!texture || !s->current.width || !s->current.height) return;
    struct wlr_render_texture_options opts = {
        .texture = texture,
        .dst_box = {x, y, s->current.width, s->current.height},
        .transform = wlr_output_transform_invert(s->current.transform),
    };
    wlr_surface_get_buffer_source_box(s, &opts.src_box);
    wlr_render_pass_add_texture(pass, &opts);
}

static void copy_window(struct wlr_ext_image_capture_source_v1 *base,
        struct wlr_ext_image_copy_capture_frame_v1 *frame,
        struct wlr_ext_image_capture_source_v1_frame_event *event) {
    (void)event;
    struct window_source *source = wl_container_of(base, source, base);
    if (frame->buffer->width != (int)base->width || frame->buffer->height != (int)base->height) {
        wlr_ext_image_copy_capture_frame_v1_fail(frame,
            EXT_IMAGE_COPY_CAPTURE_FRAME_V1_FAILURE_REASON_BUFFER_CONSTRAINTS);
        return;
    }
    struct wlr_render_pass *pass = wlr_renderer_begin_buffer_pass(
        viewport->output->renderer, frame->buffer, NULL);
    if (!pass) goto failed;
    wlr_render_pass_add_rect(pass, &(struct wlr_render_rect_options){
        .box = {0, 0, base->width, base->height},
        .blend_mode = WLR_RENDER_BLEND_MODE_NONE,
    });
    wlr_surface_for_each_surface(source->top->base->surface, draw_surface, pass);
    if (!wlr_render_pass_submit(pass)) goto failed;
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    wlr_ext_image_copy_capture_frame_v1_ready(frame, WL_OUTPUT_TRANSFORM_NORMAL, &now);
    return;
failed:
    wlr_ext_image_copy_capture_frame_v1_fail(frame, EXT_IMAGE_COPY_CAPTURE_FRAME_V1_FAILURE_REASON_UNKNOWN);
}

static void window_metadata(struct window_source *source) {
    if (!source->handle) return;
    struct wlr_ext_foreign_toplevel_handle_v1_state state = {
        .title = source->top->title ? source->top->title : "",
        .app_id = source->top->app_id ? source->top->app_id : "",
    };
    wlr_ext_foreign_toplevel_handle_v1_update_state(source->handle, &state);
}

static void window_create(struct window_source *s, struct wlr_xdg_toplevel *top) {
    static const struct wlr_ext_image_capture_source_v1_interface impl = {
        .schedule_frame = request_window_frame, .copy_frame = copy_window,
    };
    s->top = top;
    struct wlr_ext_foreign_toplevel_handle_v1_state state = {
        .title = top->title ? top->title : "", .app_id = top->app_id ? top->app_id : "",
    };
    s->handle = wlr_ext_foreign_toplevel_handle_v1_create(window_list, &state);
    if (!s->handle) return;
    s->handle->data = s;
    wlr_ext_image_capture_source_v1_init(&s->base, &impl);
    s->base.shm_formats = calloc(2, sizeof(uint32_t));
    if (!s->base.shm_formats) exit(1);
    s->base.shm_formats[0] = DRM_FORMAT_XRGB8888;
    s->base.shm_formats[1] = DRM_FORMAT_ARGB8888;
    s->base.shm_formats_len = 2;
    s->timer = wl_event_loop_add_timer(wl_display_get_event_loop(display), window_frame, s);
    if (!s->timer) exit(1);
    LISTEN(top->base->surface->events.commit, s->commit, source_commit);
    source_commit(&s->commit, top->base->surface);
}

static void window_destroy(struct window_source *s) {
    if (!s->handle) return;
    DROP(s->commit);
    wl_event_source_remove(s->timer);
    wlr_ext_image_capture_source_v1_finish(&s->base);
    wlr_ext_foreign_toplevel_handle_v1_destroy(s->handle);
    memset(s, 0, sizeof(*s));
}

static void create_source(struct wl_client *client, struct wl_resource *res,
                          uint32_t id, struct wl_resource *handle) {
    (void)res;
    struct wlr_ext_foreign_toplevel_handle_v1 *h =
        wlr_ext_foreign_toplevel_handle_v1_from_resource(handle);
    struct window_source *s = h ? h->data : NULL;
    if (!wlr_ext_image_capture_source_v1_create_resource(s ? &s->base : NULL, client, id))
        wl_client_post_no_memory(client);
}

static void destroy_manager(struct wl_client *client, struct wl_resource *res) {
    (void)client;
    wl_resource_destroy(res);
}

static void bind_manager(struct wl_client *client, void *data, uint32_t version, uint32_t id) {
    (void)data;
    static const struct ext_foreign_toplevel_image_capture_source_manager_v1_interface impl = {
        .create_source = create_source, .destroy = destroy_manager,
    };
    struct wl_resource *r = wl_resource_create(client,
        &ext_foreign_toplevel_image_capture_source_manager_v1_interface, version, id);
    if (r) wl_resource_set_implementation(r, &impl, NULL, NULL);
    else wl_client_post_no_memory(client);
}

static void window_capture_init(void) {
    window_list = wlr_ext_foreign_toplevel_list_v1_create(display, 1);
    source_manager = wl_global_create(display,
        &ext_foreign_toplevel_image_capture_source_manager_v1_interface, 1, NULL, bind_manager);
    if (!window_list || !source_manager || !wlr_ext_image_copy_capture_manager_v1_create(display, 1))
        exit(1);
}
