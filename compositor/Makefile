WLR := $(shell pkg-config --exists wlroots-0.19 && echo wlroots-0.19 || echo wlroots-0.18)
CC ?= cc
CFLAGS ?= -O2 -g
DEPS = wayland-server pixman-1 libpng libdrm
CPPFLAGS += -DWLR_USE_UNSTABLE -Ibuild -I$(shell pkg-config --variable=includedir $(WLR))/$(WLR) $(shell pkg-config --cflags $(DEPS))
LDLIBS += $(shell pkg-config --libs $(DEPS)) -l$(WLR)
PROTOCOLS := $(shell pkg-config --variable=pkgdatadir wayland-protocols)

all: build/oneframed

build/xdg-shell-protocol.h: $(PROTOCOLS)/stable/xdg-shell/xdg-shell.xml
	mkdir -p build
	wayland-scanner server-header $< $@

build/oneframed: compositor/src/server.c build/xdg-shell-protocol.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -std=c11 -Wall -Wextra -Werror $< $(LDFLAGS) $(LDLIBS) -o $@
