# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  packageCount ? 100,
  checksPerPackage ? 1000,
  ...
}:
let
  totalChecks = toString (packageCount * checksPerPackage);
in
{
  name = "Caught Error Evaluation Speed Test";
  description = "Evaluate ${toString packageCount} packages that each run ${toString checksPerPackage} checks with `builtins.tryEval`. Every check stops with an error, which the flake catches. The results show how long an evaluator needs for these errors, compared to the same checks without errors.";
  steps = [
    ../../evaluator_test_steps.py
    (import ../../evaluation_timing_constants.nix {
      repositoryTestStates = {
        with-errors = [
          "first_eval"
          "half_of_graph_known"
          "whole_graph_known"
          "same_commit"
        ];
        without-errors = [
          "first_eval"
          "whole_graph_known"
        ];
      };
      dependencyCountsByRepo = {
        with-errors = 0;
        without-errors = 0;
      };
      newDrvCountByState = {
        first_eval = packageCount;
        half_of_graph_known = packageCount / 2;
        whole_graph_known = 0;
        same_commit = 0;
      };
    })
    ../../evaluation_timing_steps.py
  ];
  flake = lib-perf.writeTryEvalFlakeRepo {
    inherit
      pkgs
      packageCount
      checksPerPackage
      ;
    repositoriesWithErrors = [ "with-errors" ];
  };
  repositoryNames = [
    "with-errors"
    "without-errors"
  ];
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "evaluating-nix-code";
    metric = "with_errors_first_eval_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    with_errors_first_eval_seconds = "nixpkgs stops with an error for packages that are broken, insecure or not available on a platform. A flake that builds many packages can catch these errors with `builtins.tryEval` to leave the packages out.";
    with_errors_half_of_graph_known_seconds = "This is the case for a normal commit that changes half of the packages. A tool without saved results does all checks again, but writes only the .drv files of the changed packages.";
    with_errors_whole_graph_known_seconds = "This is the case for commits that change only documentation. A tool without saved results does all checks again, but writes no .drv files.";
    with_errors_same_commit_seconds = "CI systems and developers often evaluate the same commit again. A tool with an evaluation cache can return the saved result without the checks.";
    without_errors_first_eval_seconds = "The same new packages with checks that return `false` instead of an error. The difference to the first evaluation with errors is the time that the errors cost.";
    without_errors_whole_graph_known_seconds = "The same checks without errors, after a commit that changes only documentation. The difference to the result with errors is the time that the errors cost.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = import ../../evaluator_cache_limits.nix ++ [
    "All packages together do ${totalChecks} checks. nixpkgs has about as many packages, but most of them don't stop with an error."
    "Each check calls one function that stops with `throw`. An error inside many nested function calls can take more time. This test doesn't measure that."
    "Both flakes write the same number of .drv files with the same content, except for their version. The packages have no dependencies."
    "The test measures only `throw` and `builtins.tryEval`. A tool that stops the evaluation of a job with an error message can need a different time."
    "Gradient is a server and also saves the packages in its database and the .drv files in its binary cache. Its time includes this work."
    "The packages use no nixpkgs code. Nothing is built."
    "All packages of the first evaluation are new, but the Nix store already contains packages of earlier rounds. Every result is the median of 3 rounds. The machine is idle before each evaluation."
  ];
}
