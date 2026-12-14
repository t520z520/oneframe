include compositor/Makefile

test: all
	python3 -m unittest discover -s tests -v

clean:
	rm -rf build

.PHONY: all test clean

WESTON = $(shell pkg-config --exists libweston-16 && echo libweston-16 || echo libweston-14)
build/seat.so: benchmarks/seat.c
	mkdir -p build
	$(CC) -shared -fPIC -o $@ $< $(shell pkg-config --cflags --libs $(WESTON) wayland-server)

benchmark: all build/seat.so
	python3 -m benchmarks.compare
	python3 -m benchmarks.report build/results/raw.jsonl

.PHONY: benchmark

test-plugins: all
	PYTHONPATH=$(CURDIR) python3 -m unittest discover -s plugins/hermes -v
	ONEFRAME_SOURCE=1 node --test plugins/openclaw/test.ts

.PHONY: test-plugins

# Loaded only by native clients of a paced display.
all: build/egl-shim/libEGL.so build/egl-shim/liboneframe-interval.so

build/egl-shim/libEGL.so: runtime/egl/interval.c
	mkdir -p $(@D)
	$(CC) $(CFLAGS) $(shell pkg-config --cflags egl) -shared -fPIC -o $@ $< \
		$(LDFLAGS) -Wl,--no-as-needed -l:libEGL.so.1 -ldl

build/egl-shim/liboneframe-interval.so: runtime/egl/interval.c
	mkdir -p $(@D)
	$(CC) $(CFLAGS) $(shell pkg-config --cflags egl) -shared -fPIC -o $@ $< $(LDFLAGS) -ldl
