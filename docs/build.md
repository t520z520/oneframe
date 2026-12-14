# Building One Frame

Run commands from the repository root. The Nix development shell includes the compiler, Python, Node.js, Foot, Weston and two sample clients. Use a fresh build when changing toolchains.

```sh
nix develop
make -B test test-plugins
python3 -m benchmarks.experiment
```

Outside the development shell, run `nix flake check -L` to test the packaged CLI and both adapters. The adapters are libraries for testing session capture. They do not register tools in either framework.

## Packages

| Component | Purpose | Build |
| --- | --- | --- |
| [compositor](../compositor/) | C server, Wayland scheduling and PNG encoding | `nix build .#compositor` |
| [runtime](../runtime/) | Python session lifecycle, CLI and observation requests | `nix build .#runtime` |
| [OpenClaw adapter](../plugins/openclaw/) | TypeScript client for the CLI | `nix build .#openclaw` |
| [Hermes adapter](../plugins/hermes/) | Python interface to the same runtime | `nix build .#hermes` |

## Debian 13 without Nix

On Debian 13 (trixie), including a Debian WSL2 distro, install the build dependencies as root.

```sh
apt-get update
apt-get install -y build-essential pkg-config python3 libwlroots-0.18-dev \
    libwayland-bin wayland-protocols libpng-dev weston
```

As a regular user, run these from the checkout.

```sh
make test
python3 -m benchmarks.experiment
python3 oneframe.py --width 320 --height 320 --frames 3 --interval 1 -- weston-simple-shm
```

Open `frames/0001.png` through `0003.png`. The CLI overwrites matching filenames. Choose another directory with `--output`. The JSON lines report counters and whether any new buffer arrived during each observation.
