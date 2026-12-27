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
      importCounts = builtins.fromJSON (builtins.readFile ./nixpkgs_import_counts.json);

      importNixpkgs =
        number:
        import nixpkgs {
          inherit (selected) system;
          config = { };
          overlays = [
            (_: previous: {
              hello = previous.hello.overrideAttrs {
                pname = "hello-${toString number}";
                salt = selected.input;
              };
            })
          ];
        };
    in
    {
      hydraJobs = builtins.listToAttrs (
        builtins.genList (number: {
          name = "job-${toString number}";
          value = (importNixpkgs number).hello;
        }) importCounts.${selected.repository_name}
      );
    };
}
