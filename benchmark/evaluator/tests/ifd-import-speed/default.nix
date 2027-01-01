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
  resultVersion = 2;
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
  topic = {
    id = "writing-the-build-graph";
    metric = "first_eval_ms_per_derivation";
    includesEvaluation = true;
  };
  metrics =
    lib.mapAttrs
      (_: relevanceDescription: {
        inherit relevanceDescription;
        unit = "ms/import";
      })
      {
        first_eval_ms_per_derivation = "Tools like haskell.nix generate Nix code, build it and import it during evaluation. Evaluation stops at each import until that build completes.";
        ms_per_derivation_lower_half_known = "Most commits change only some of the imported files. Compare this time with the first evaluation to see how much a tool saves if half of them are already built.";
      }
    // lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
      eval_seconds_whole_graph_known = "Documentation changes create a new commit with the same imported files. All files are already built, so this value shows how long a tool needs to read or check them again.";
      same_commit_eval_seconds = "CI systems often evaluate the same commit again. Tools with an evaluation cache can skip most of this work. Other tools read all imported files again.";
    };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 12;
  knownLimits = import ../../evaluator_one_job_limits.nix ++ [
    "The time includes the builds of the imported files. Each build only writes a short text, but Nix needs time to start it."
    "All tools write .drv files through the Nix daemon. Command line tools run as a normal user."
    "The results per import are the evaluation time divided by the number of all imported files. If the lower half is known, only the upper half is new, so the time per new file is about twice as high. The results in seconds are the time of the whole evaluation."
    "Every result is the median of 3 rounds. The machine is idle before every evaluation."
    "The time includes the start of the tool and the copy of the flake into the Nix store."
  ];
}
