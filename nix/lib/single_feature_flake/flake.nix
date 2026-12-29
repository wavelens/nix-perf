# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    { self }:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      nixPackage = builtins.fromJSON (builtins.readFile ./nix_package.json);
      feature = import (./features + "/${selected.repository_name}.nix") {
        inherit self;
        nix = builtins.appendContext nixPackage { ${nixPackage}.path = true; };
        mkShellDerivation =
          script: attributes:
          derivation (
            {
              name = "single-feature";
              inherit (selected) system;
              salt = selected.input;
              builder = "/bin/sh";
              args = [
                "-c"
                script
              ];
            }
            // attributes
          );
      };
    in
    {
      hydraJobs = feature.hydraJobs or { job = feature; };
    };
}
