# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  programs = import ../../random_file_programs.nix { inherit pkgs; };
  configuration.system.extraDependencies = [ programs ];
in
{
  name = "Build Result Transfer Speed Test";
  description = "One package writes 1 GiB of random text on a builder, as one file or as 8,192 files. The result is the speed at which it reaches the server.";
  resultVersion = 2;
  steps = ./build_and_measure_transfer_speed.py;
  flake = lib-perf.writeRandomFilesJobFlakeRepo {
    inherit pkgs programs;
    totalBytes = 1024 * 1024 * 1024;
    smallFileBytes = 128 * 1024;
  };
  repositoryNames = [
    "deleted-large-file"
    "large-file"
    "deleted-small-files"
    "small-files"
  ];
  machines = {
    client = {
      inherit configuration;
      memoryMiB = 4 * 1024;
      diskMiB = 16 * 1024;
    };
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
    id = "result-transfer-speed";
    metric = "build_result_transfer_mebibytes_per_second";
    includesEvaluation = false;
  };
  metrics = {
    build_result_transfer_mebibytes_per_second = {
      relevanceDescription = "A finished build needs to reach the server before users can download it. Other builders wait for this transfer on many CI systems.";
      unit = "MiB/s";
      better = "higher";
    };
    small_file_transfer_speed = {
      relevanceDescription = "Many packages contain thousands of small files, for example documentation or Node.js modules. Some tools need much longer for them than for one large file.";
      unit = "MiB/s";
      better = "higher";
    };
    cpu_seconds_per_gib = {
      unit = "s/GiB";
      relevanceDescription = "Transfers use CPU time on both the builder and the server. Builds and other transfers can't use that time.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "Every measurement builds each package 5 times in a changing order and uses the median difference."
    "The transfer time is the difference to a build that writes the same files and deletes them. It includes everything that Nix does with a finished package on the builder, such as the calculation of its hash."
    "The CPU time is the processor time of all machines for the package with one file, also as the difference to the build that deletes it. It includes the work that follows the build."
    "Nix, tribuchet, Hydra and grey-havens copy the package into the Nix store of the server. Gradient compresses it and saves it in its own binary cache on the server. nix-grpc-store does the same with its niks3 binary cache. The time stops when the tool reports a finished build. The test then checks that the server lists the package and can deliver it unchanged."
    "grey-havens asks Slurm for the job status at intervals that double from 0.05 to 6.4 seconds. This wait can differ by about 1 second between the two builds and the results include this difference."
    "The text compresses to about 75% of its size. Most real packages compress better."
    "One builder sends one package at a time. The results say nothing about many transfers at the same time."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The results don't include the limits of a real network."
  ];
}
