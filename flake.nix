{
  description = "One Frame headless Wayland compositor and Python controller";

  # This branch still packages the wlroots 0.18 ABI.
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-25.11";

  outputs = { self, nixpkgs }:
    let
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
              wlroots_0_18 wayland wayland-protocols pixman libpng libdrm libxkbcommon
            ];
            makeFlags = [ "-f" "compositor/Makefile" ];
            installPhase = ''
              install -Dm755 build/oneframed "$out/bin/oneframed"
            '';
            meta.mainProgram = "oneframed";
          };
          openclaw = pkgs.runCommand "oneframe-openclaw" {} ''
            mkdir -p "$out"
            cp ${./plugins/openclaw}/{package.json,index.ts} "$out/"
          '';
          hermes = pkgs.python3Packages.buildPythonPackage {
            pname = "oneframe-hermes";
            version = "0.1.0";
            src = ./plugins/hermes;
            pyproject = true;
            build-system = [ pkgs.python3Packages.setuptools ];
            dependencies = [ self.packages.${system}.runtime ];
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
            packages = [ pkgs.nodejs_24 pkgs.python3 packages.test-clients pkgs.weston pkgs.foot ];
          };
        });

      checks = forLinux (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          packages = self.packages.${system};
        in {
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
            nativeBuildInputs = [ pkgs.python3 packages.test-clients ];
          } ''
            cp -r ${self} source
            chmod -R u+w source
            cd source
            export ONEFRAME_SERVER=${packages.compositor}/bin/oneframed
            python3 -m unittest discover -s tests -v
            ${packages.default}/bin/oneframe --frames 1 -- weston-simple-shm
            test -s frames/0001.png
            touch "$out"
          '';
        });
    };
}
