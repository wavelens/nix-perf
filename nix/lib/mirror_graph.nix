# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

# The real derivation graph of the dispatch mirror packages, with packages
# that finish immediately. The files in mirror_graphs have one entry per
# derivation that Nix needs for the first packages of mirror_packages.nix,
# from the bootstrap tools up, and the real dependencies between them.
# write_mirror_graph.py in that folder writes them.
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
{
  graphFile = system: count: ./mirror_graphs + "/${system}-${toString count}.json";

  # One package per derivation of the real graph, with a stable name for the
  # count of built packages, and a root that depends on the mirrored packages.
  mkMirrorGraphRoot =
    {
      graph,
      salt,
      system,
    }:
    let
      mirrors = builtins.genList (
        index:
        mkBasicDrv {
          name = "mirror-${toString (builtins.elemAt graph.layer_of_derivation index)}-${toString (index + 1)}";
          inherit system salt;
          deps = map (builtins.elemAt mirrors) (builtins.elemAt graph.dependencies index);
        }
      ) graph.derivations;
    in
    mkBasicDrv {
      name = "graph-mirror-${toString graph.package_count}";
      inherit system salt;
      deps = map (builtins.elemAt mirrors) graph.packages;
    };
}
