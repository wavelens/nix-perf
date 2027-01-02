# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  dependencies,
  smallPackagesPerBuild ? 1,
  testModeDependencies ? dependencies,
}:
let
  builderCount = 8;
  secondsPerPackage = 5;
  programs = import ./random_file_programs.nix { inherit pkgs; };
  machines = import ./scheduler_test_machines.nix {
    inherit pkgs builderCount;
    coresPerBuilder = 1;
  };
in
{
  steps = [
    ./build_attempt_steps.py
    ./shared_dependency_timing_steps.py
  ];
  flake = lib-perf.writeSharedDependencyJobFlakeRepo {
    inherit
      pkgs
      programs
      secondsPerPackage
      smallPackagesPerBuild
      dependencies
      ;
  };
  # The same dependency names, so the repositories and the metrics keep their names.
  testMode.flake = lib-perf.writeSharedDependencyJobFlakeRepo {
    inherit
      pkgs
      programs
      secondsPerPackage
      smallPackagesPerBuild
      ;
    dependencies = testModeDependencies;
  };
  repositoryNames = lib.concatMap (
    dependency:
    [ dependency ] ++ map (number: "${dependency}-commit${toString number}") (lib.range 1 builderCount)
  ) (lib.attrNames dependencies);
  testUseCapacityScheduler = true;
  testSpreadCommitPackages = true;
  machines = lib.mapAttrs (
    _: machine:
    machine
    // {
      configuration.imports = [
        machine.configuration
        { system.extraDependencies = [ programs ]; }
      ];
    }
  ) machines;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 25;
  knownLimits = [
    "Every package waits for ${toString secondsPerPackage} seconds and uses almost no CPU time. Each builder has 1 CPU core and builds one package at a time."
    "The time includes the evaluation of all commits."
    "Each measurement has 5 rounds with new packages for both kinds of dependencies, in alternating order. The results are the medians."
    "tribuchet can fail this test. A builder prepares the next package while another package is still in progress. Sometimes the prepared package never starts, even though the builder is free again."
    "grey-havens asks Slurm for the job status at intervals that double from 0.05 to 6.4 seconds. The results include this wait."
    "All repositories belong to the same Hydra or Gradient project."
    "All virtual machines run on the same computer. The results don't include the limits of a real network."
  ];
}
