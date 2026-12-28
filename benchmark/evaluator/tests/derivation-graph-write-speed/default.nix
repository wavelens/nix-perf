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
  steps = [
    ../../evaluator_test_steps.py
    ../../graph_ms_per_node.py
  ];
  build = lib-perf.mkGraphRoot (graph // { inherit (pkgs.stdenv.hostPlatform) system; });
  flake = lib-perf.writeBenchmarkGraphRepo (graph // { inherit pkgs; });
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics =
    lib.mapAttrs
      (_: relevanceDescription: {
        inherit relevanceDescription;
        unit = "ms/derivation";
      })
      {
        first_eval_ms_per_derivation = "A change to a basic package creates new .drv files for all packages that depend on it. No build can start before the evaluator has written them.";
        second_eval_ms_per_derivation = "CI systems often evaluate code that hasn't changed. Tools with an evaluation cache can skip most of this work. Other tools evaluate everything again.";
        ms_per_derivation_lower_half_known = "Most commits change only some packages. Compare this time with the first evaluation to see how much a tool saves if it already knows half of them.";
      };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 5;
  knownLimits = [
    "All tools write .drv files through the Nix daemon. Command line tools run as a normal user. Similar times for different command line tools suggest that the daemon sets the speed, not the evaluator."
    "Each result is the evaluation time divided by the number of all derivations in the graph. For the third result only the upper half of the graph is new, so the time per new derivation is about twice as high. The second result is a repeated evaluation without changes. Tools with an evaluation cache get close to 0."
    "The flake has one job. Only iets and fix can spread the evaluation of one job over many CPU cores. The other tools use only one of their workers."
    "The time includes the start of the tool and the copy of the flake into the Nix store."
    "All packages in a layer depend on the 100 packages of the layer below, so the graph has about 1 million dependency links. Real packages have fewer direct dependencies. Tools that store every link in a database need more time here than on real packages."
    "The packages have no source files and use no nixpkgs code. The results say nothing about the speed of large Nix expressions."
    "iets runs `iets build --no-build`, because `iets eval-jobs` has no evaluation cache."
    "evix runs with its daemon and `--replay`. The daemon doesn't check for changes, which is safe because the address of the flake contains the commit."
    "gradient is a Gradient server with one worker on the same machine. Its time includes the download of the repository, the database and the wait for the result, which the test requests every 0.1 seconds or less often."
  ];
}
