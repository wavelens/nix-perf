# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  breadth ? 10,
  depth ? 50,
  ...
}:
{
  name = "IFD Import Speed Test";
  description = "Evaluate one package that imports ${toString (breadth * depth)} files from other builds. The files form ${toString depth} layers of ${toString breadth} files. Each file needs the content of a file in the previous layer.";
  steps = [
    ../../evaluator_test_steps.py
    ../../graph_ms_per_node.py
  ];
  flake = lib-perf.writeImportGraphRepo {
    inherit pkgs breadth depth;
    sharedBottomLayerCount = depth / 2;
  };
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics =
    lib.mapAttrs
      (_: relevanceDescription: {
        inherit relevanceDescription;
        unit = "ms/import";
      })
      {
        first_eval_ms_per_derivation = "Tools like haskell.nix generate Nix code, build it and import it during evaluation. Evaluation stops at each import until that build completes.";
        second_eval_ms_per_derivation = "All files are already built, so this value shows the time that a tool needs to read or check them again.";
        ms_per_derivation_lower_half_known = "Most commits change only some of the imported files. Compare this time with the first evaluation to see how much a tool saves if half of them are already built.";
      };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 5;
  knownLimits = [
    "The time includes the builds of the imported files. Each build only writes a short text, but Nix needs time to start it."
    "All tools write .drv files through the Nix daemon. Command line tools run as a normal user."
    "Each result is the evaluation time divided by the number of all imported files. For the third result only the upper half of the graph is new, so the time per new file is about twice as high. The second result is a repeated evaluation without changes. Tools with an evaluation cache get close to 0."
    "The flake has one job. Only iets and fix can spread the evaluation of one job over many CPU cores. The other tools use only one of their workers."
    "The time includes the start of the tool and the copy of the flake into the Nix store."
    "iets runs `iets build --no-build`, because `iets eval-jobs` has no evaluation cache."
    "evix runs with its daemon and `--replay`. The daemon doesn't check for changes, which is safe because the address of the flake contains the commit."
    "gradient is a Gradient server with one worker on the same machine. Its time includes the download of the repository, the database and the wait for the result, which the test requests every 0.1 seconds or less often."
  ];
}
