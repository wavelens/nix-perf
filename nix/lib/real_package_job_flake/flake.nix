# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  inputs.nixpkgs = {
    url = "http://client:8000/nixpkgs.tar.gz";
    flake = false;
  };

  outputs =
    { nixpkgs, ... }:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      realPackages = import ./mirror_packages.nix;
      packageCount = builtins.fromJSON (builtins.readFile ./package_count.json);
      pkgs = import nixpkgs {
        inherit (selected) system;
        config = { };
        overlays = [ ];
      };
    in
    {
      hydraJobs =
        if selected.repository_name == "program-start" then
          {
            job = derivation {
              name = "program-start-${builtins.substring 0 5 (builtins.readFile "${nixpkgs}/lib/.version")}";
              inherit (selected) system;
              builder = "/bin/sh";
            };
          }
        else
          builtins.listToAttrs (
            map (name: {
              name = realPackages.shortName name;
              value = realPackages.saltPackage selected.input (realPackages.getPackage pkgs name);
            }) (realPackages.takeNames packageCount)
          );
    };
}
