# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  configuration.system.extraDependencies = [ pkgs.coreutils ];
  dependentCount = 5000;
in
{
  name = "Failed Dependency Test";
  description = "One package fails while ${toString dependentCount} packages that depend on it wait in the queue. The result is the time from this failure until the scheduler reports the commit as failed.";
  steps = ./failure_timing_steps.py;
  flake = lib-perf.writeFailingDependentJobFlakeRepo {
    inherit pkgs dependentCount;
    secondsUntilFailure = 60;
  };
  machines = {
    server = {
      inherit configuration;
      cpuCores = 4;
      memoryMiB = 16 * 1024;
      diskMiB = 32 * 1024;
    };
    builder = {
      inherit configuration;
      cpuCores = 2;
      memoryMiB = 4 * 1024;
      diskMiB = 32 * 1024;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics.dependency_failure_to_commit_failure_ms = {
    unit = "ms";
    relevanceDescription = "A broken compiler or library can stop thousands of packages. Developers see the final result of a commit only after the scheduler has handled all of them.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "The time starts when the failing build ends on the builder. It ends when Hydra or Gradient reports the final result, or when the command of Nix, nix-grpc-store, tribuchet or grey-havens ends."
    "The result includes the way of the failure from the builder to the server."
    "Hydra and Gradient save in a database that each waiting package failed. Nix, nix-grpc-store and tribuchet end all waiting builds and list the packages in their error message. grey-havens stops the whole build at the first failure and doesn't handle the waiting packages one by one."
    "Every waiting package is a job of the flake and depends directly on the failing package. Longer dependency chains can take more time."
    "The test asks Hydra, Gradient and grey-havens for the result with pauses of up to 0.2 seconds. This and the request itself make the measured time slightly too long."
    "The test looks for the failing build on the builder every 0.01 seconds, so the recorded failure can be a few hundredths of a second late."
    "grey-havens builds one derivation that depends on every package of the commit, as one Slurm job on one builder."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
