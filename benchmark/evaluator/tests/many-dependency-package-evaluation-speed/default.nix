# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  packageCount ? 200,
  dependencyCount ? 1000,
  ...
}:
let
  dependencyCountsByRepo = {
    many-dependencies = dependencyCount;
    one-dependency = 1;
  };
in
{
  name = "Many Dependencies Evaluation Speed Test";
  description = "Evaluate ${toString packageCount} packages that each depend on ${toString dependencyCount} other packages. The results show how fast an evaluator collects these dependencies and writes them to the .drv files, compared to the same packages with one dependency each.";
  steps = [
    ../../evaluator_test_steps.py
    (import ../../evaluation_timing_constants.nix {
      repositoryTestStates = {
        many-dependencies = [
          "first_eval"
          "half_of_graph_known"
          "whole_graph_known"
          "same_commit"
        ];
        one-dependency = [
          "first_eval"
          "whole_graph_known"
        ];
      };
      inherit dependencyCountsByRepo;
      newDrvCountByState = {
        first_eval = packageCount + dependencyCount;
        half_of_graph_known = packageCount / 2;
        whole_graph_known = 0;
        same_commit = 0;
      };
    })
    ../../evaluation_timing_steps.py
  ];
  flake = lib-perf.writeSharedDependencyCountJobFlakeRepo {
    inherit
      pkgs
      packageCount
      dependencyCount
      dependencyCountsByRepo
      ;
  };
  repositoryNames = [
    "many-dependencies"
    "one-dependency"
  ];
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "writing-the-build-graph";
    metric = "many_dependencies_first_eval_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    many_dependencies_first_eval_seconds = "Collections such as TeX Live, Python environments and the system of a NixOS machine depend on hundreds or thousands of packages. The evaluator has to collect all of them for every new package before a build can start.";
    many_dependencies_half_of_graph_known_seconds = "This is the case for a normal commit that changes half of the packages. Their dependencies stay the same. A tool has to write only the .drv files of the changed packages, but it can find out which ones changed only after collecting all dependencies.";
    many_dependencies_whole_graph_known_seconds = "This is the case for commits that change only documentation. The tools collect all dependencies again, but write no .drv files. The difference to the first evaluation is mostly the time for writing and registering the new .drv files. For Gradient, it also includes saving them in its database and binary cache.";
    many_dependencies_same_commit_seconds = "CI systems and developers often evaluate the same commit again. A tool with an evaluation cache can return the saved result.";
    one_dependency_first_eval_seconds = "The same new packages with one dependency each. The difference to the first evaluation with many dependencies is the time that the dependencies cost.";
    one_dependency_whole_graph_known_seconds = "The same packages with one dependency each, after a commit that changes only documentation. The difference to the result with many dependencies is the time for collecting them and for creating and hashing the longer .drv files.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = import ../../evaluator_cache_limits.nix ++ [
    "Every package contains a text with the store paths of ${toString dependencyCount} small packages, one per line. A Nix evaluator records which store paths a text contains and every recorded path becomes a dependency. For the packages with one dependency, the flake removes these records with `builtins.unsafeDiscardStringContext`, so the text stays the same."
    "One of the small packages depends on all the others and every package depends on this one. All tools therefore have to write the same number of .drv files in both cases, also the tools that write only packages that a job needs."
    "Each package creates its text with `builtins.concatStringsSep`. Other ways of combining texts can be slower or faster."
    "The test compares only 1 and ${toString dependencyCount} dependencies, so it doesn't show how the time grows with more of them."
    "All packages have the same ${toString dependencyCount} dependencies. In real projects, they often differ. A tool that notices the common part can save time."
    "All tools write .drv files through the Nix daemon. It checks every dependency of a new .drv file. Tools with several processes can write several files at the same time."
    "Gradient is a server and also saves the packages and their dependencies in its database and the .drv files in its binary cache. Its time includes this work."
    "The packages use no nixpkgs code. Nothing is built."
    "All packages of the first evaluation are new, but the Nix store already contains packages of earlier rounds. Every result is the median of 3 rounds. The machine is idle before each evaluation."
  ];
}
