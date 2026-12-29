# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  machine = import ../../evaluator_machine.nix;
  features = lib-perf.nixFeatureLabels // {
    evaluation-cache = "Evaluation cache";
    git-commit-count = "Commit count (self.revCount)";
    other-jobs-after-error = "Other jobs after a broken job";
  };
in
{
  name = "Feature Support Test";
  description = "Evaluate one small package for each Nix feature. A tool supports a feature if it writes the same .drv file as Nix.";
  steps = [
    ../../evaluator_test_steps.py
    ./check_features.py
  ];
  flake = lib-perf.writeSingleFeatureFlake pkgs;
  repositoryNames = lib.attrNames features;
  inherit features;
  featuresRelevanceDescription = "Flakes that use an unsupported feature often need changes before they work with this tool. Without an evaluation cache, repeated evaluations take longer.";
  machines.client = machine // {
    configuration.imports = [
      machine.configuration
      ../../../../nix/machines/all_nix_features.nix
    ];
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  sizes = lib.genAttrs [ "small" "full" ] (_: {
    machineSets = 1;
    inputsPerMachineSet = 1;
    repetitions = 1;
  });
  timeoutSeconds = 1800;
  expectedMeasurementMinutes = 3;
  knownLimits = [
    "A check mark means that the tool wrote the same .drv file as Nix for one small package. It doesn't mean that every use of the feature works."
    "The tools only evaluate the packages. Nix builds each package once before the test to show that the example works."
    "A tool has an evaluation cache if the second evaluation of an unchanged flake takes less than half the time of the first one."
    "All experimental features are on in the Nix settings of the machine."
    "The flake for other jobs after a broken job has two jobs. One stops with `throw`. A tool has a check mark if it still evaluates the other job. Nix runs `nix eval` for both jobs, which stops at the first error unless the expression catches it with `builtins.tryEval`. fix runs `fix eval` and iets runs `iets eval-jobs`. `iets build --no-build` also stops at the first error."
    "Flakes can use the number of commits as a version number. Gradient evaluates the flake from a folder in the Nix store without the Git history, so `self.revCount` is missing."
    "gradient is a Gradient server with one worker on the same machine."
    "Recursive Nix isn't in the table, because it only matters during a build. The scheduler test checks it."
    "For all other features, iets runs `iets build --no-build`, because `iets eval-jobs` has no evaluation cache."
    "evix runs with its daemon and `--replay`. The daemon doesn't check for changes, which is safe because the address of the flake contains the commit."
    "`fix` follows Nix 2.18. It reads the experimental features from the Nix settings, but only knows `flakes`, `fetch-tree` and `pipe-operators`."
  ];
}
