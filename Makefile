CC ?= cc
CFLAGS ?= -O2 -g
DEPS = wayland-server pixman-1 libpng libdrm
CPPFLAGS += -DWLR_USE_UNSTABLE -Ibuild -I$(shell pkg-config --variable=includedir wlroots-0.18)/wlroots-0.18 $(shell pkg-config --cflags $(DEPS))
LDLIBS += $(shell pkg-config --libs $(DEPS)) -lwlroots-0.18
PROTOCOLS := $(shell pkg-config --variable=pkgdatadir wayland-protocols)

all: build/oneframed

build/xdg-shell-protocol.h: $(PROTOCOLS)/stable/xdg-shell/xdg-shell.xml
	mkdir -p build
	wayland-scanner server-header $< $@

build/oneframed: src/server.c build/xdg-shell-protocol.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -std=c11 -Wall -Wextra -Werror $< $(LDFLAGS) $(LDLIBS) -o $@

test: all
	python3 -m unittest discover -s tests -v

clean:
	rm -rf build

.PHONY: all test clean

build/seat.so: benchmarks/seat.c
	mkdir -p build
	$(CC) -shared -fPIC -o $@ $< $(shell pkg-config --cflags --libs libweston-14 wayland-server)

benchmark: all build/seat.so
	python3 -m benchmarks.compare
	python3 -m benchmarks.report build/results/raw.jsonl

.PHONY: benchmark
