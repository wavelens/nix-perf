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
  packagesPerCommit = 8;
  mebibytesPerPackage = 64;
  totalGibibytes = builderCount * packagesPerCommit * mebibytesPerPackage / 1024;
  programs = import ../../random_file_programs.nix { inherit pkgs; };
  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs builderCount;
    coresPerBuilder = 1;
  };
  addPrograms =
    machine:
    machine
    // {
      configuration.imports = [
        machine.configuration
        { system.extraDependencies = [ programs ]; }
      ];
    };
in
{
  name = "Eight Builders Transfer Speed Test";
  description = "${toString builderCount} commits with ${toString packagesPerCommit} packages each arrive at the same time. Every package has ${toString mebibytesPerPackage} MiB of random text, ${toString totalGibibytes} GiB in total. The result is the time until ${toString builderCount} builders have built all packages and sent them to the server.";
  steps = ./eight_builder_commit_timing_steps.py;
  flake = lib-perf.writeRandomFilesJobFlakeRepo {
    inherit pkgs programs;
    jobNames = map (number: "job${toString number}") (lib.range 1 packagesPerCommit);
    totalBytes = mebibytesPerPackage * 1024 * 1024;
    smallFileBytes = 128 * 1024;
  };
  repositoryNames =
    lib.concatMap (kind: map (number: "${kind}${toString number}") (lib.range 1 builderCount))
      [
        "large-file"
        "deleted-large-file"
      ];
  testUseCapacityScheduler = true;
  machines = {
    builder = addPrograms machines.builder;
    server = addPrograms machines.server // {
      memoryMiB = 16 * 1024;
      diskMiB = 64 * 1024;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "moving-build-results";
    metric = "eight_commits_with_files_seconds";
    includesEvaluation = true;
  };
  metrics = {
    eight_commits_with_files_seconds.relevanceDescription = "Many builders often finish packages at the same time. If the server receives them too slowly, the builders wait instead of starting their next build and additional builders don't help.";
    eight_commits_without_files_seconds.relevanceDescription = "The same commits, but every package deletes its text at the end of the build. The difference to the time with files is the additional time for calculating hashes, compressing, sending and saving the files.";
  };
  timeoutSeconds = 1800;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "The ${toString builderCount} commits start one after another within 0.4 to 1.6 seconds. Gradient evaluates one commit at a time and Hydra 4, which are their defaults. The other tools evaluate all ${toString builderCount} at the same time."
    "grey-havens reserves one builder for each commit and copies all ${toString packagesPerCommit} packages to the server after the last build. A transfer therefore never delays the next build of this commit."
    "The time includes the evaluation of all commits and everything that Nix does with a finished package on the builder, such as the calculation of its hash."
    "A builder can start its next package while another builder still sends one. The difference between the two results can therefore be smaller than the time of all transfers."
    "Each measurement has 5 rounds with new packages, in alternating order. The results are the medians."
    "Nix, tribuchet, Hydra and grey-havens copy the packages into the Nix store of the server. Gradient and nix-grpc-store compress them and save them in their own binary cache on the server. The time stops when the tool reports all commits as finished. Right after that, the test checks that the server lists every package."
    "grey-havens asks Slurm for the job status at intervals that double from 0.05 to 6.4 seconds. The results include this wait."
    "The text compresses to about 75% of its size. Most real packages compress better."
    "The server has 4 CPU cores. Every builder has 1 CPU core and builds one package at a time."
    "tribuchet can fail this test. A builder prepares the next package while another package is still in progress. Sometimes the prepared package never starts, even though the builder is free again."
    "All virtual machines run on the same computer and share its disks. The results don't include the limits of a real network."
  ];
}
