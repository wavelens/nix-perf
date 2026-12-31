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
in
{
  name = "Remote Build Memory Test";
  description = "Build 640 packages on another machine, 32 at the same time. Each build waits for 20 seconds. The results are the additional memory that the CI server needs during these builds and its highest total memory use.";
  steps = ./server_memory_steps.py;
  flake = lib-perf.writeSleepJobFlakeRepo {
    inherit pkgs;
    packageCount = 640;
    secondsPerPackage = 20;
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
  topic = {
    id = "server-memory";
    metric = "peak_remote_build_memory_increase_mib";
    includesEvaluation = false;
  };
  metrics = {
    peak_remote_build_memory_increase_mib = {
      unit = "MiB";
      relevanceDescription = "The server needs memory for connections, for the state of every build and for receiving results. Without free memory, Linux stops the CI system and its running builds fail.";
    };
    peak_remote_build_total_memory_mib = {
      unit = "MiB";
      relevanceDescription = "Shows how much memory the whole server used at most during the builds, including the operating system, the idle CI system and its database.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = [
    "The benchmark reads the memory use of the idle server and then evaluates the flake. It starts the builds and reads the memory use every 0.05 seconds until all results have arrived on the server. The memory increase is the highest value during the builds minus the value of the idle server. The total memory is the highest value itself."
    "Both results include memory that a tool keeps after the evaluation, such as the list of packages. They don't include memory that the tool returns before the builds start."
    "The memory includes all processes on the server and shared memory. It leaves out files that Linux keeps in memory."
    "Hydra and Gradient store their data in PostgreSQL, grey-havens uses MariaDB for Slurm. The caches of these databases fill during the builds and are part of the result. The PostgreSQL cache can use up to 4 GiB. The server of nix-grpc-store also runs its niks3 binary cache with a PostgreSQL database and Garage storage. Their memory is part of the result."
    "Nix and tribuchet load the list of packages and ask the upstream cache for each of them after the builds have started. nix-grpc-store and grey-havens ask the upstream cache from the builder."
    "tribuchet starts one small program on the server for every running or waiting build, up to 64 in this test. Their memory is part of the result."
    "The builds only wait, have no dependencies and print no log lines. Packages with large results, long logs or many dependencies can need more memory."
    "Two measurements on the same computer gave different totals for the memory use of Gradient, at 1,231 MiB and 1,420 MiB. Compare similar results only after several measurements."
    "With builds that finish immediately, Nix needs much more memory: it starts all of them before it collects the first result. The waiting time of 20 seconds prevents this, because Nix can start 32 builds in less time."
    "The builder can build 32 packages at the same time. More builders and more parallel builds can need more memory on the server."
    "grey-havens builds one derivation that depends on every package of the flake, as one Slurm job on one builder. It copies all results to the server after the last build. Nix, tribuchet and Hydra copy each result after its build."
    "Gradient uses its scheduling policy `round-robin`. Its default policy also limits the builds to the free CPU cores of a builder. Its worker opens at most 64 connections to Nix on a builder."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
