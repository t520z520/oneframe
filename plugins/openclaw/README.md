# One Frame for OpenClaw

Run OpenClaw's computer-use tools on a private Linux desktop. Wayland apps that wait for frame callbacks can stop drawing between screenshots. Continuous preview and apps that render independently can still consume CPU.

## Requirements

- Linux with Nix flakes. Tested on x86-64 with Node 24.22.3 and the OpenClaw 2026.12.11 npm distribution, including its bundled CUA Driver. Use the same distribution for the CLI and worker. The adapter depends on the layout of the bundled extension.
- The separate One Frame launcher. Installing this plugin alone does not start a desktop. Run it inside the same sandbox as OpenClaw and the GUI apps.

## Setup

Use a dedicated profile. Install a release archive with `openclaw plugins install ./t520z520-oneframe-0.1.0.tgz`. Once listed on ClawHub, use `openclaw plugins install clawhub:@t520z520/oneframe` instead. Review the archive source and requested capabilities before accepting the installation prompts. Merge these settings into your OpenClaw configuration, preserving any other allowed plugins. Only one provider can register the computer commands.

```json
{
  "plugins": {
    "allow": ["oneframe"],
    "entries": {
      "oneframe": { "enabled": true },
      "cua-computer": { "enabled": false }
    }
  },
  "desktop": { "host": { "enabled": false, "managed": false } }
}
```

Stop any gateway already serving this profile. From a checkout of the matching [One Frame source](https://github.com/t520z520/oneframe), run the following commands.

```sh
nix run .#desktop -- --native -- openclaw plugins inspect oneframe --runtime
nix run .#desktop -- --native -- openclaw gateway run
```

Start GUI apps inside this session. Use the existing computer-use tools to list windows and take a screenshot. Outside the launcher the provider stays inactive. For X11 compatibility omit `--native`. See [viewer setup and optional Chromium configuration](https://github.com/t520z520/oneframe/tree/main/plugins#openclaw-control-ui).

## Access and maintenance

The plugin can read screenshots, window metadata and accessibility data, and send input through the host's CUA Driver and private One Frame socket. It runs grim for window captures and Python with Pillow for cropping. The launcher supplies these dependencies. Setting `isolatedChromium` to an absolute executable path lets the plugin start a separate browser with the host's Playwright installation, access websites and handle files. Use a non-root account and keep host approvals enabled. All clients on this display share its contents. The display is not a security sandbox.

Maintained by [t520z520](https://github.com/t520z520). [Report a compatibility issue](https://github.com/t520z520/oneframe/issues) with your OpenClaw and One Frame versions.

## License

[MIT](LICENSE)
