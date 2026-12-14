// The direct-link preload has no EGL dependency. The libEGL.so proxy also
// links the real libEGL.so.1 for clients that use dlopen and handle lookup.
#define _GNU_SOURCE
#include <EGL/egl.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

EGLBoolean EGLAPIENTRY eglSwapInterval(EGLDisplay dpy, EGLint requested) {
    PFNEGLSWAPINTERVALPROC next = dlsym(RTLD_NEXT, "eglSwapInterval");
    if (!next) return EGL_FALSE;
    const char *force = getenv("ONEFRAME_FORCE_INTERVAL");
    EGLint applied = requested == 0 && force && !strcmp(force, "1") ? 1 : requested;
    EGLBoolean ok = next(dpy, applied);
    if (getenv("ONEFRAME_EGL_TRACE"))
        fprintf(stderr, "OneFrame EGL requested=%d applied=%d ok=%u\n", requested, applied, ok);
    return ok;
}
