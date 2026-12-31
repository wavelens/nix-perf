# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
    in
    {
      hydraJobs.job = (import ./mirror_graph.nix).mkMirrorGraphRoot {
        graph = builtins.fromJSON (builtins.readFile ./mirror.json);
        inherit (selected) system;
        salt = selected.input;
      };
    };
}
