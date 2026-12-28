# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      jobNames = builtins.fromJSON (builtins.readFile ./job_names.json);
      pkgs = import ./. {
        inherit (selected) system;
        config = { };
        overlays = [
          (_: previous: {
            glib = previous.glib.overrideAttrs { NIX_PERF_SALT = selected.input; };
          })
        ];
      };
    in
    {
      hydraJobs =
        if selected.repository_name == "program-start" then
          {
            job = derivation {
              name = "program-start";
              inherit (selected) system;
              builder = "/bin/sh";
            };
          }
        else
          builtins.listToAttrs (
            map (name: {
              inherit name;
              value = pkgs.${name};
            }) jobNames
          );
    };
}
