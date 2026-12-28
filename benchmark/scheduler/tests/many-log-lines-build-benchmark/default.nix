# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  builderCount = 8;
in
{
  name = "Build Log Test";
  description = "8 packages print 400,000 log lines each at the same time. The result is the additional time compared to the same packages without output.";
  steps = ./build_log_steps.py;
  flake = lib-perf.writePrintAndDiscardJobFlakeRepo {
    inherit pkgs;
    packageCount = builderCount;
    linesPerPackage = 400000;
  };
  repositoryNames = [
    "printed-lines"
    "discarded-lines"
  ];
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 16 * 1024;
      diskMiB = 32 * 1024;
    };
    builder = {
      machineCount = builderCount;
      cpuCores = 2;
      memoryMiB = 4 * 1024;
      diskMiB = 16 * 1024;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    microseconds_per_log_line = {
      unit = "µs/line";
      relevanceDescription = "Compilers and test suites print many lines. A CI system that stores them slowly makes the build itself wait.";
    };
    server_cpu_microseconds_per_log_line = {
      unit = "µs/line";
      relevanceDescription = "The server receives the logs of all builders. A high value limits how many builds with long logs can run at the same time.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "The results are the difference between two builds. The first one writes the lines to `/dev/null`, the second one prints them. Evaluation, scheduling and the loop that creates the lines take the same time in both."
    "The time per line covers everything that happens to a line: the Nix daemon on the builder, the transfer and the storage on the server. The CPU time is the processor time of the whole server, until the work that follows the build has ended."
    "The time ends when the tool reports the build as finished. The test then checks that the server has every line."
    "grey-havens sends the lines to the server but keeps the log only on the builder. The test checks the log there."
    "grey-havens asks Slurm for the job status at intervals that double from 0.05 to 6.4 seconds. This wait can differ by about 1 second between the two builds and the results include this difference."
    "Each log has about 27 MB. This stays below the default limits of all tools, so the benchmark changes none of them. Gradient leaves out lines above 32 MiB per minute and Hydra stops a build above 64 MiB."
    "The packages print their lines as fast as possible. Real builds print fewer lines per second, so their logs slow them down less."
    "The tools decide which builder gets a package. Two packages on the same builder share its 2 CPU cores. grey-havens builds all packages of a flake on one builder."
    "Hydra compresses a finished log after the build. This is part of the CPU time, but not of the time per line."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "Hydra looks for free builders every second, not every 120 seconds. Every builder can build 32 packages at the same time. Gradient uses its scheduling policy `round-robin`, because its default policy limits the builds to the free CPU cores of a builder. Its worker opens at most 64 connections to Nix on a builder. The default of 304 for 32 packages can need more memory than a builder has."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
