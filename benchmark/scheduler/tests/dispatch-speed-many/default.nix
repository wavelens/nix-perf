# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  graph = {
    breadth = 100;
    depth = 100;
    sharedBottomLayerCount = 50;
  };
  repositoryCount = 32;
in
{
  name = "Dispatch Speed Many Test";
  description = "Build 32 separate flakes at the same time. Each one has 10,000 packages that finish immediately, in 100 layers with 100 packages each. The 50 lowest layers are the same in all flakes, so every flake shares half of its packages with the others.";
  steps = ../../test_steps.py;
  build = lib-perf.mkGraphRoots (
    graph
    // {
      count = repositoryCount;
      inherit (pkgs.stdenv.hostPlatform) system;
    }
  );
  inherit repositoryCount;
  flake = lib-perf.writeBenchmarkGraphRepo (graph // { inherit pkgs; });
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 48 * 1024;
      diskMiB = 100 * 1024;
    };
    builder = {
      machineCount = 16;
      cpuCores = 2;
      memoryMiB = 3 * 1024;
      diskMiB = 32 * 1024;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics.milliseconds_per_build.unit = "ms/build";
  timeoutSeconds = 3 * 24 * 3600;
  expectedMeasurementMinutes = 3 * 60;
  sizes = {
    small = {
      machineSets = 3;
      inputsPerMachineSet = 1;
      repetitions = 1;
    };
    full = {
      machineSets = 5;
      inputsPerMachineSet = 1;
      repetitions = 1;
    };
  };
  knownLimits = [
    "The time starts after the evaluation of all flakes. The results say nothing about evaluation speed."
    "Hydra has no way to pause builders, so its time includes the start of the builder service. Gradient already has its builders connected."
    "The measured time includes loading the dependency graph for Nix. Hydra and Gradient load it before."
    "Hydra looks for free builders every second, not every 120 seconds. Otherwise Hydra can miss a builder that connected recently and wait up to 120 seconds."
    "The packages do no work, so the results say nothing about real builds."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
