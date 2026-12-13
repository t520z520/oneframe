FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential pkg-config python3 libwlroots-0.18-dev libwayland-bin \
    wayland-protocols libpng-dev weston && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/oneframe
COPY Makefile oneframe.py experiment.py ./
COPY src/ src/
COPY tests/ tests/
COPY benchmarks/ benchmarks/
RUN make
USER 65534:65534
CMD ["python3", "experiment.py"]
