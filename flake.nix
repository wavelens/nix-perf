/*
  SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>

  SPDX-License-Identifier: MIT
*/

{
  description = "Trustworthy, reproducible benchmarks for the Nix ecosystem";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
    gradient.url = "github:wavelens/gradient/main";
    niks3.url = "github:Mic92/niks3";
    nix-scheduler-hook.url = "git+https://codeberg.org/lisanna/nix-scheduler-hook?ref=dev-saronic";
    nix-grpc-store = {
      url = "github:Mic92/nix-grpc-store";
      inputs = {
        nixpkgs.follows = "nixpkgs";
        nixpkgs-stable.follows = "nixpkgs";
        niks3.follows = "niks3";
      };
    };
    tribuchet = {
      url = "github:Mic92/tribuchet";
      inputs = {
        nixpkgs.follows = "nixpkgs";
        treefmt-nix.follows = "";
        nix-darwin.follows = "";
      };
    };
    iets.url = "github:numtide/iets";
    evix.url = "github:manic-systems/evix";
    fix.url = "github:psyclyx/fix";
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
      ...
    }@inputs:
    let
      lib-perf = import ./nix/lib {
        inherit (nixpkgs) lib;
        inherit inputs;
      };
      linuxOutputs = flake-utils.lib.eachSystem [ "x86_64-linux" "aarch64-linux" ] (
        system:
        let
          pkgs = import nixpkgs { inherit system; };
          inherit (pkgs) lib;

          nix-perf = pkgs.callPackage ./nix/packages/nix-perf.nix { };

          makeApps =
            type: toolsDir: testsDir:
            lib-perf.makeFlakeApps {
              inherit
                pkgs
                type
                toolsDir
                testsDir
                ;
              agent = nix-perf;
              source = self;
            };
          exampleApps =
            makeApps "scheduler" ./benchmark/scheduler/tools ./nix/tests/examples/scheduler
            //
              makeApps "known-sleep-benchmark" ./nix/tests/examples/known-sleep-benchmark/tools
                ./nix/tests/examples/known-sleep-benchmark/tests;
        in
        {
          packages = {
            inherit nix-perf;
            default = nix-perf;
            website = pkgs.runCommand "nix-perf-website" { } "${self.apps.${system}.website.program} $out";
          };

          apps =
            lib.concatMapAttrs (
              type: _: makeApps type (./benchmark + "/${type}/tools") (./benchmark + "/${type}/tests")
            ) (lib.filterAttrs (_: kind: kind == "directory") (builtins.readDir ./benchmark))
            // exampleApps
            // {
              upload-aws-image = {
                type = "app";
                meta.description = "Copy the newest NixOS image into your AWS account";
                program = toString (
                  pkgs.writeShellScript "upload-aws-image" ''
                    exec ${lib.getExe nix-perf} upload-aws-image "$@"
                  ''
                );
              };
              website = {
                type = "app";
                meta.description = "Build the website";
                program = toString (
                  pkgs.writeShellScript "website" ''
                    exec ${lib.getExe nix-perf} website ${
                      lib-perf.writeBenchmarkTypesJson {
                        inherit pkgs;
                        directory = ./benchmark;
                      }
                    } ${./benchmark} "$@"
                  ''
                );
              };
            };

          checks = {
            inherit nix-perf;
            inherit (self.packages.${system}) website;
          }
          //
            lib.mapAttrs
              (
                name: app:
                pkgs.runCommand name {
                  requiredSystemFeatures = [
                    "kvm"
                    "nixos-test"
                  ];
                } "${app.program} --size single --output $out"
              )
              {
                inherit (exampleApps)
                  scheduler-hydra-build-chain
                  scheduler-gradient-build-chain
                  known-sleep-benchmark-all-sleep
                  ;
              };

          devShells.default = pkgs.mkShell {
            packages = [ nix-perf.pythonForTests ];
            NIX_PERF_WEBSITE_FILES = nix-perf.websiteFiles;
          };
        }
      );
    in
    nixpkgs.lib.recursiveUpdate linuxOutputs (
      flake-utils.lib.eachSystem [ "x86_64-linux" "aarch64-linux" "aarch64-darwin" ] (
        system:
        let
          pkgs = import nixpkgs { inherit system; };
          inherit (pkgs) lib;
        in
        {
          checks = {
            reuse = import ./nix/tests/reuse.nix { inherit pkgs lib; };
            formatting = import ./nix/tests/formatting.nix { inherit pkgs lib; };
          };
          formatter = pkgs.nixfmt;

          # Not under `packages`, so that `nix flake check` does not evaluate it.
          legacyPackages =
            lib-perf.benchmarkBuilds {
              inherit pkgs;
              directory = ./benchmark;
            }
            // {
              # Each graph is 100 nodes wide, plus the root: only the depth differs.
              graph-1k = lib-perf.mkGraphRoot {
                inherit system;
                breadth = 100;
                depth = 10;
              };
              graph-10k = lib-perf.mkGraphRoot {
                inherit system;
                breadth = 100;
                depth = 100;
              };
              graph-100k = lib-perf.mkGraphRoot {
                inherit system;
                breadth = 100;
                depth = 1000;
              };
            };
        }
      )
    )
    // {
      lib = lib-perf;
    };
}
