# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      size = builtins.fromJSON (builtins.readFile ./graph_size.json);
    in
    {
      hydraJobs.graph = (import ./dependency_graph.nix).mkGraphRoot (
        size
        // {
          inherit (selected) system;
          salt = selected.input;
          sharedSalt = selected.shared_input;
        }
      );
    };
}
