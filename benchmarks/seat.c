// Weston 14's headless backend has no wl_seat. Foot requires one even
// without input devices. Mirror One Frame's empty seat on a private display.
#include <libweston/libweston.h>

void weston_seat_init(struct weston_seat *, struct weston_compositor *, const char *);
void weston_seat_release(struct weston_seat *);

static struct weston_seat seat;

static void cleanup(struct wl_listener *listener, void *data) {
    (void)data;
    wl_list_remove(&listener->link);
    weston_seat_release(&seat);
}

int wet_module_init(struct weston_compositor *compositor, int *argc, char **argv) {
    (void)argc;
    (void)argv;
    static struct wl_listener destroy = { .notify = cleanup };
    weston_seat_init(&seat, compositor, "seat0");
    wl_signal_add(&compositor->destroy_signal, &destroy);
    return 0;
}
