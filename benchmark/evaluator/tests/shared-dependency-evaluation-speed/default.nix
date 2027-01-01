# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  jobCount ? 20000,
  sharedLayerCount ? 20,
  additionsPerDerivation ? 3000,
  ...
}:
{
  name = "Shared Dependency Evaluation Speed Test";
  description = "Evaluate ${toString jobCount} jobs that share ${toString jobCount} dependencies, and ${toString jobCount} jobs that each have one dependency of their own. Parallel workers often evaluate shared dependencies again.";
  resultVersion = 2;
  steps = [
    ../../evaluator_test_steps.py
    ./flake_timing_test.py
  ];
  flake = lib-perf.writeManyJobFlakeRepo {
    inherit
      pkgs
      jobCount
      sharedLayerCount
      additionsPerDerivation
      ;
  };
  repositoryNames = [
    "separate-dependencies"
    "shared-dependencies"
  ];
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "writing-the-build-graph";
    metric = "ms_per_derivation_shared_dependencies";
    includesEvaluation = true;
  };
  metrics =
    lib.mapAttrs
      (_: relevanceDescription: {
        inherit relevanceDescription;
        unit = "ms/derivation";
      })
      {
        ms_per_derivation_separate_dependencies = "Shows the speed for packages without anything in common. Compare it with the result for shared dependencies to see repeated work.";
        ms_per_derivation_shared_dependencies = "The packages of real repositories share most of their dependencies. Tools with several workers often evaluate the same dependency once per worker, which takes longer.";
        ms_per_derivation_separate_dependencies_new_jobs_known_dependencies = "Most commits change packages but not their dependencies. Compare it with the first evaluation to see how much a tool saves if it already knows every dependency.";
        ms_per_derivation_shared_dependencies_new_jobs_known_dependencies = "Shows whether workers still evaluate the same shared dependencies several times after a commit that changes only the jobs.";
        ms_per_derivation_separate_dependencies_no_package_change = "Documentation changes create a new commit with the same packages. This value shows how long a tool needs to find out that no package has changed.";
        ms_per_derivation_shared_dependencies_no_package_change = "The same for packages with shared dependencies. A higher value than with separate dependencies can mean repeated work, although nothing has changed.";
        cpu_ms_per_derivation_separate_dependencies = "Shows the CPU time without repeated work. It is the reference for the CPU time with shared dependencies.";
        cpu_ms_per_derivation_shared_dependencies = "A value far above the CPU time with separate dependencies means that the tool evaluates dependencies several times. This work takes CPU cores from other jobs.";
      }
    // {
      same_commit_eval_seconds.relevanceDescription = "CI systems often evaluate the same commit again. Tools with an evaluation cache can skip most of this work. Other tools evaluate everything again.";
    };
  timeoutSeconds = 14400;
  expectedMeasurementMinutes = 60;
  knownLimits = import ../../evaluator_cache_limits.nix ++ [
    "Both flakes have the same number of jobs and .drv files and each job has one direct dependency. The shared dependencies form ${toString sharedLayerCount} layers and also depend on each other, which adds ${
      toString (jobCount - jobCount / sharedLayerCount)
    } links. The difference between separate and shared dependencies therefore includes some work that isn't repeated. Nix shows how much."
    "Nix evaluates all jobs in one process and never repeats work, so its CPU time is the reference."
    "The results per derivation divide the time by the ${toString (2 * jobCount)} derivations of a flake in every state. After a commit with known dependencies, only half of them are new. The result in seconds is the time of the whole evaluation of the flake with shared dependencies."
    "The CPU time belongs to the first evaluation and covers the whole machine: the tool, the Nix daemon and, for Gradient, its server and database."
    "Every derivation adds up ${toString additionsPerDerivation} numbers, which stands for the evaluation work of a package. Real packages can need more or less."
    "The test uses no nixpkgs code. The results say nothing about the speed of large Nix expressions."
    "The time includes the start of the tool and the copy of the flake into the Nix store."
    "Every result is the median of 3 rounds. The machine is idle before every evaluation."
  ];
}
