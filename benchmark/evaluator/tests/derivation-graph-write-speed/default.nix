# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  breadth ? 100,
  depth ? 100,
  ...
}:
let
  graph = {
    inherit breadth depth;
    sharedBottomLayerCount = depth / 2;
  };
  derivationCount = breadth * depth;
in
{
  name = "Derivation Graph Write Speed Test";
  description = "Evaluate one package with ${toString derivationCount} new dependencies and write every .drv file. The dependencies form ${toString depth} layers of ${toString breadth} packages.";
  resultVersion = 2;
  steps = [
    ../../evaluator_test_steps.py
    ../../graph_ms_per_node.py
  ];
  build = lib-perf.mkGraphRoot (graph // { inherit (pkgs.stdenv.hostPlatform) system; });
  flake = lib-perf.writeBenchmarkGraphRepo (graph // { inherit pkgs; });
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "writing-the-build-graph";
    metric = "first_eval_ms_per_derivation";
    includesEvaluation = true;
  };
  metrics =
    lib.mapAttrs
      (_: relevanceDescription: {
        inherit relevanceDescription;
        unit = "ms/derivation";
      })
      {
        first_eval_ms_per_derivation = "A change to a basic package creates new .drv files for all packages that depend on it. No build can start before the evaluator has written them.";
        ms_per_derivation_lower_half_known = "Most commits change only some packages. Compare this time with the first evaluation to see how much a tool saves if it already knows half of them.";
      }
    // lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
      eval_seconds_whole_graph_known = "Documentation changes create a new commit with the same packages. This value shows how long a tool needs to find out that no package has changed.";
      same_commit_eval_seconds = "CI systems often evaluate the same commit again. Tools with an evaluation cache can skip most of this work. Other tools evaluate everything again.";
    };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 12;
  knownLimits = import ../../evaluator_one_job_limits.nix ++ [
    "All tools write .drv files through the Nix daemon. Command line tools run as a normal user. Similar times for different command line tools suggest that the daemon sets the speed, not the evaluator."
    "The results per derivation are the evaluation time divided by the number of all derivations in the graph. If the lower half is known, only the upper half is new, so the time per new derivation is about twice as high. The results in seconds are the time of the whole evaluation."
    "Every result is the median of 3 rounds. The machine is idle before every evaluation."
    "The time includes the start of the tool and the copy of the flake into the Nix store."
    "All packages in a layer depend on the 100 packages of the layer below, so the graph has about 1 million dependency links. Real packages have fewer direct dependencies. Tools that store every link in a database need more time here than on real packages."
    "The packages have no source files and use no nixpkgs code. The results say nothing about the speed of large Nix expressions."
  ];
}
