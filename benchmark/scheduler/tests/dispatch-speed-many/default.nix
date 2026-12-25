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
  };
  repositoryCount = 32;
in
{
  name = "Dispatch speed: many";
  description = "Build 32 separate flakes at the same time. Each one has 10,000 packages that finish immediately, in 100 layers with 100 packages each.";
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
  metrics.seconds = { };
  timeoutSeconds = 3 * 24 * 3600;
  expectedMeasurementMinutes = 24 * 60;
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
    "Hydra evaluates up to 4 flakes at once, Gradient 1 and Nix all 32. Hydra and Gradient use their default settings."
    "The time includes fetching and evaluating the flake."
    "The packages do no work, so the results say nothing about real builds."
    "Hydra and Gradient run with PostgreSQL settings from their own NixOS modules. Gradient's module tunes PostgreSQL, Hydra's module doesn't."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
