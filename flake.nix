{
  description = "One Frame headless Wayland compositor and Python controller";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs = { self, nixpkgs }:
    let
      cuaLibraries = pkgs: pkgs.lib.makeLibraryPath (with pkgs; [
        libxkbcommon libx11 libxi libxtst libxrandr libxcb libxfixes libxext
        libxcomposite libxcursor libxkbfile libxrender libxinerama libxdamage
        libglvnd wayland
      ]);
      forLinux = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ];
    in {
      packages = forLinux (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          # nixpkgs disables Weston's example clients. Build just the two
          # used by our integration tests and callback experiment.
          clients = pkgs.weston.overrideAttrs (old: {
            pname = "oneframe-test-clients";
            mesonFlags = builtins.filter (s: !(pkgs.lib.hasPrefix "-Dsimple-clients=" s))
              old.mesonFlags ++ [ "-Dsimple-clients=shm,damage" ];
            ninjaFlags = [ "clients/weston-simple-shm" "clients/weston-simple-damage" ];
            doCheck = false;
            installPhase = ''
              install -Dm755 clients/weston-simple-{shm,damage} -t "$out/bin"
            '';
          });
        in {
          test-clients = clients;
          compositor = pkgs.stdenv.mkDerivation {
            pname = "oneframed";
            version = "0-unstable";
            src = pkgs.lib.fileset.toSource {
              root = ./.;
              fileset = pkgs.lib.fileset.unions [ ./compositor ];
            };
            nativeBuildInputs = with pkgs; [ pkg-config wayland-scanner ];
            buildInputs = with pkgs; [
              wlroots_0_19 wayland wayland-protocols pixman libpng libdrm libxkbcommon
            ];
            makeFlags = [ "-f" "compositor/Makefile" ];
            installPhase = ''
              install -Dm755 build/oneframed "$out/bin/oneframed"
            '';
            meta.mainProgram = "oneframed";
          };
          pacing = pkgs.stdenv.mkDerivation {
            name = "oneframe-pacing";
            src = ./runtime/egl;
            buildInputs = [ pkgs.libglvnd ];
            buildPhase = ''
              $CC -O2 -shared -fPIC interval.c -o libEGL.so -Wl,--no-as-needed -l:libEGL.so.1 -ldl
              $CC -O2 -shared -fPIC interval.c -o liboneframe-interval.so -ldl
            '';
            installPhase = ''
              install -Dm755 -t "$out/lib/oneframe" *.so
            '';
          };
          desktop = pkgs.writeShellApplication {
            name = "oneframe-desktop";
            runtimeInputs = with pkgs; [ xwayland openbox xdotool dbus x11vnc wayvnc wtype grim wlrctl ];
            text = ''
              if [[ -z "''${FONTCONFIG_FILE:-}" && ! -f /etc/fonts/fonts.conf ]]; then
                export FONTCONFIG_FILE="${pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts ]; }}"
              fi
              export XDG_DATA_DIRS="${pkgs.at-spi2-core}/share:''${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
              export LD_LIBRARY_PATH="${cuaLibraries pkgs}''${LD_LIBRARY_PATH:+:}''${LD_LIBRARY_PATH:-}"
              export ONEFRAME_IMAGE_PYTHON="${pkgs.python3.withPackages (ps: [ ps.pillow ])}/bin/python3"
              exec ${self.packages.${system}.runtime}/bin/oneframe-desktop "$@"
            '';
          };
          hermes-panel = pkgs.writeShellApplication {
            name = "oneframe-hermes";
            runtimeInputs = [ self.packages.${system}.desktop ];
            text = ''
              exec oneframe-desktop --native --panel hermes -- "''${HERMES_PYTHON:?Set HERMES_PYTHON}" -m hermes_cli.main "$@"
            '';
          };
          action-tests = pkgs.writeShellApplication {
            name = "oneframe-actions";
            runtimeInputs = with pkgs; [ chromium nodejs_24 yad xdotool
              (python3.withPackages (ps: [ ps.pygobject3 ])) self.packages.${system}.desktop ];
            text = ''
              export GI_TYPELIB_PATH="${pkgs.lib.makeSearchPath "lib/girepository-1.0" (with pkgs; [ gtk3 glib.out gobject-introspection pango.out gdk-pixbuf atk cairo harfbuzz ])}"
              export ONEFRAME_TEST_PLUGIN="${self.packages.${system}.openclaw}"
              export OF_FIXTURE_PYTHON="${pkgs.python3.withPackages (ps: [ ps.pygobject3 ])}/bin/python3"
              exec oneframe-desktop --native -- python3 ${./tests/hosts}/actions.py "$@"
            '';
          };
          openclaw = pkgs.runCommand "oneframe-openclaw" {} ''
            mkdir -p "$out"
            cp ${./plugins/openclaw}/{package.json,README.md,LICENSE,index.ts,browser.mjs,host.mjs,plugin.mjs,openclaw.plugin.json} "$out/"
          '';
          hermes = pkgs.python3Packages.buildPythonPackage {
            pname = "oneframe-hermes";
            version = "0.1.0";
            src = ./plugins/hermes;
            pyproject = true;
            build-system = [ pkgs.python3Packages.setuptools ];
            dependencies = [ self.packages.${system}.runtime ];
            postInstall = ''
              dest="$out/share/hermes/plugins/oneframe"
              install -Dm644 -t "$dest" oneframe/{__init__.py,provider.py,plugin.yaml,README.md}
              install -Dm644 -t "$dest/desktop" oneframe/desktop/plugin.js
              install -Dm644 -t "$dest/dashboard" oneframe/dashboard/{manifest.json,plugin_api.py}
            '';
            pythonImportsCheck = [ "oneframe_hermes" ];
          };
          default = self.packages.${system}.runtime;
          runtime = pkgs.python3Packages.buildPythonPackage {
            pname = "oneframe";
            version = "0.1.0";
            src = ./runtime;
            pyproject = true;
            build-system = [ pkgs.python3Packages.setuptools ];
            postPatch = ''
              substituteInPlace oneframe/pacing.py \
                --replace-fail 'PACKAGED = ""' 'PACKAGED = "${self.packages.${system}.pacing}/lib/oneframe"'
              substituteInPlace oneframe/__init__.py \
                --replace-fail 'else "oneframed"' 'else "${self.packages.${system}.compositor}/bin/oneframed"'
            '';
            pythonImportsCheck = [ "oneframe" ];
            meta.mainProgram = "oneframe";
          };
        });

      devShells = forLinux (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          packages = self.packages.${system};
        in {
          default = pkgs.mkShell {
            FONTCONFIG_FILE = pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts ]; };
            inputsFrom = [ packages.compositor ];
            packages = with pkgs; [ nodejs_24 python3 libglvnd self.packages.${system}.test-clients weston foot
              xwayland xauth openbox xterm xdotool xclip xwininfo xmessage xrandr
              grim wtype wlrctl wl-clipboard wayvnc wayland-utils dbus at-spi2-core x11vnc yad ];
            ONEFRAME_DATA = "${pkgs.at-spi2-core}/share";
            ONEFRAME_CUA_LIBS = cuaLibraries pkgs;
          };
        });

      checks = forLinux (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          packages = self.packages.${system};
        in {
          desktop = pkgs.runCommand "oneframe-desktop-test" {
            nativeBuildInputs = [ packages.desktop pkgs.python3 pkgs.yad ];
          } ''
            export HOME="$TMPDIR"
            export GSETTINGS_BACKEND=memory
            for backend in --native ""; do
              timeout 25 oneframe-desktop $backend --vnc takeover -- python3 ${./tests/hosts/vnc.py} --form
              timeout 25 oneframe-desktop $backend --vnc preview -- python3 ${./tests/hosts/vnc.py} --form --preview
            done
            touch "$out"
          '';
          adapters = pkgs.runCommand "oneframe-adapters" {
            nativeBuildInputs = [
              pkgs.nodejs_24 packages.test-clients packages.runtime
              (pkgs.python3.withPackages (_: [ packages.hermes ]))
            ];
          } ''
            cp ${packages.openclaw}/* .
            cp ${./plugins/openclaw/test.ts} test.ts
            node --test test.ts
            python3 ${./plugins/hermes/test_session.py} -v
            touch "$out"
          '';
          integration = pkgs.runCommand "oneframe-integration" {
            nativeBuildInputs = [
              pkgs.python3 pkgs.stdenv.cc packages.test-clients pkgs.foot pkgs.wtype pkgs.wlrctl
              pkgs.grim pkgs.wl-clipboard
            ];
            FONTCONFIG_FILE = pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts ]; };
          } ''
            export HOME="$TMPDIR"
            cp -r ${self} source
            chmod -R u+w source
            cd source
            export ONEFRAME_SERVER=${packages.compositor}/bin/oneframed
            mkdir -p build
            ln -s ${packages.pacing}/lib/oneframe build/egl-shim
            python3 -m unittest discover -s tests -v
            ${packages.default}/bin/oneframe --frames 1 -- weston-simple-shm
            test -s frames/0001.png
            touch "$out"
          '';
        });
    };
}
