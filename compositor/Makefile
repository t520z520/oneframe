WLR := $(shell pkg-config --exists wlroots-0.19 && echo wlroots-0.19 || echo wlroots-0.18)
CC ?= cc
CFLAGS ?= -O2 -g
DEPS = wayland-server pixman-1 libpng libdrm xkbcommon
CPPFLAGS += -DWLR_USE_UNSTABLE -Ibuild -I$(shell pkg-config --variable=includedir $(WLR))/$(WLR) $(shell pkg-config --cflags $(DEPS))
LDLIBS += $(shell pkg-config --libs $(DEPS)) -l$(WLR)
PROTOCOLS := $(shell pkg-config --variable=pkgdatadir wayland-protocols)

all: build/oneframed

build/xdg-shell-protocol.h: $(PROTOCOLS)/stable/xdg-shell/xdg-shell.xml
	mkdir -p build
	wayland-scanner server-header $< $@

ifeq ($(WLR),wlroots-0.19)
CPPFLAGS += -DWINDOW_CAPTURE
CAPTURE_CODE = build/ext-image-capture-source.c build/ext-foreign-toplevel-list.c
CAPTURE_HEADERS = build/ext-image-capture-source-v1-protocol.h build/ext-image-copy-capture-v1-protocol.h
define generate_protocol
build/$(1)-v1-protocol.h: $(PROTOCOLS)/staging/$(1)/$(1)-v1.xml
	mkdir -p build
	wayland-scanner server-header $$< $$@
build/$(1).c: $(PROTOCOLS)/staging/$(1)/$(1)-v1.xml
	mkdir -p build
	wayland-scanner private-code $$< $$@
endef
$(foreach name,ext-image-capture-source ext-image-copy-capture ext-foreign-toplevel-list,$(eval $(call generate_protocol,$(name))))
endif

build/oneframed: compositor/src/server.c compositor/src/desktop.h compositor/src/window-capture.h build/xdg-shell-protocol.h $(CAPTURE_HEADERS) $(CAPTURE_CODE)
	$(CC) $(CPPFLAGS) $(CFLAGS) -std=c11 -Wall -Wextra -Werror $< $(CAPTURE_CODE) $(LDFLAGS) $(LDLIBS) -o $@
