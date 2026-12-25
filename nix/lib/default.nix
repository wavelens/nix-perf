# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ lib }:
let
  mkBasicDrv =
    {
      name,
      system,
      salt,
      deps,
    }:
    derivation {
      inherit name system salt;
      builder = "/bin/sh";
      args = [
        "-c"
        (lib.concatStringsSep "\n" ((map (dep: "echo ${dep}") deps) ++ [ "echo > $out" ]))
      ];
    };
in
rec {
  mkGraph =
    {
      breadth ? 1,
      depth ? 1,
      system ? builtins.currentSystem,
      salt ? "",
    }:
    let
      mkLayer =
        deps: d:
        let
          layer = lib.genList (
            i:
            mkBasicDrv {
              name = "node-${toString d}-${toString (i + 1)}";
              inherit system salt deps;
            }
          ) breadth;
        in
        # Force each layer as it is made, so that a deep graph does not
        # overflow the evaluator's stack.
        builtins.deepSeq (map (drv: drv.drvPath) layer) layer;
    in
    if depth <= 0 then [ ] else lib.foldl' mkLayer [ ] (lib.range 1 depth);

  mkGraphRoot =
    {
      breadth ? 1,
      depth ? 1,
      system ? builtins.currentSystem,
      salt ? "",
    }@args:
    mkBasicDrv {
      name = "graph-${toString breadth}x${toString depth}";
      inherit system salt;
      deps = mkGraph args;
    };
}
