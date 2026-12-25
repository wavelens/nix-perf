# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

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
        (builtins.concatStringsSep "\n" ((map (dep: "echo ${dep}") deps) ++ [ "echo > $out" ]))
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
      sharedBottomLayerCount ? 0,
      sharedSalt ? "",
    }:
    let
      mkLayer =
        deps: d:
        let
          layer = builtins.genList (
            i:
            mkBasicDrv {
              name = "node-${toString d}-${toString (i + 1)}";
              inherit system deps;
              salt = if d <= sharedBottomLayerCount then sharedSalt else salt;
            }
          ) breadth;
        in
        # Force each layer as it is made, so that a deep graph does not
        # overflow the evaluator's stack.
        builtins.deepSeq (map (drv: drv.drvPath) layer) layer;
    in
    if depth <= 0 then
      [ ]
    else
      builtins.foldl' mkLayer [ ] (builtins.genList (number: number + 1) depth);

  mkGraphRoot =
    {
      breadth ? 1,
      depth ? 1,
      system ? builtins.currentSystem,
      salt ? "",
      sharedBottomLayerCount ? 0,
      sharedSalt ? "",
    }@args:
    mkBasicDrv {
      name = "graph-${toString breadth}x${toString depth}";
      inherit system salt;
      deps = mkGraph args;
    };

  mkGraphRoots =
    {
      count,
      breadth ? 1,
      depth ? 1,
      system ? builtins.currentSystem,
      salt ? "",
      sharedBottomLayerCount ? 0,
    }:
    mkBasicDrv {
      name = "graphs-${toString count}x${toString breadth}x${toString depth}";
      inherit system salt;
      deps = builtins.genList (
        index:
        mkGraphRoot {
          inherit
            breadth
            depth
            system
            sharedBottomLayerCount
            ;
          sharedSalt = salt;
          salt = "${salt}-${toString (index + 1)}";
        }
      ) count;
    };
}
