{
  description = "Development environment for the per-app reclaim simulator";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      supportedSystems = [ "aarch64-linux" "x86_64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;
    in {
      devShells = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
          python = pkgs.python312.withPackages (pythonPackages: with pythonPackages; [
            matplotlib
            mypy
            numpy
            orjson
            pandas
            pydantic
            pytest
            ruff
            typer
            jsonschema
          ]);
          simulatorCli = pkgs.writeShellScriptBin "simulator" ''
            exec ${python}/bin/python -m simulator.cli.app "$@"
          '';
        in {
          default = pkgs.mkShell {
            packages = [
              python
              pkgs.nodejs_22
              simulatorCli
            ];

            shellHook = ''
              export PYTHONPATH="$PWD''${PYTHONPATH:+:$PYTHONPATH}"
            '';
          };
        });
    };
}
