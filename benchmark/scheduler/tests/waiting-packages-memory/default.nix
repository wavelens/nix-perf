# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  builderCount = 2;
  secondsPerRunningBuild = 3000;
  fewPackages = 20;
  manyPackages = 20000;
  dependentCountsByRepo = {
    few-packages = fewPackages;
    many-packages = manyPackages;
  };
in
{
  name = "Waiting Packages Memory Test";
  description = "${toString manyPackages} packages wait for one running build. The results are the memory that the CI server uses during this time and before, while only ${toString fewPackages} packages wait.";
  steps = [
    (builtins.toFile "waiting_packages.py" ''
      WAITING_PACKAGES_BY_REPO = {"few-packages": ${toString fewPackages}, "many-packages": ${toString manyPackages}}
    '')
    ../../build_attempt_steps.py
    ./waiting_memory_steps.py
  ];
  flake = lib-perf.writeFailingDependentJobFlakeRepo {
    inherit pkgs dependentCountsByRepo;
    secondsUntilFailure = secondsPerRunningBuild;
  };
  repositoryNames = lib.attrNames dependentCountsByRepo;
  machines = lib.recursiveUpdate (import ../../scheduler_test_machines.nix {
    inherit pkgs builderCount;
    coresPerBuilder = 2;
  }) { server.memoryMiB = 16 * 1024; };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "server-memory";
    metric = "server_memory_mib_with_20000_waiting_packages";
    includesEvaluation = false;
  };
  metrics = {
    server_memory_mib_with_20000_waiting_packages = {
      unit = "MiB";
      relevanceDescription = "An update of a compiler or of nixpkgs can make tens of thousands of packages wait for hours. Without enough free memory, Linux stops the CI system.";
    };
    server_memory_mib_with_20_waiting_packages = {
      unit = "MiB";
      relevanceDescription = "The memory of the same server with almost no work, including the operating system and the databases of the CI system. The difference to the value with many packages is the memory for the waiting packages.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "There are two commits. Each has one package that only sleeps. All other packages of the commit are jobs of the flake that depend directly on this package. The second commit arrives while the first one still waits."
    "After each commit, the test waits until the tool has all packages in its queue, the sleeping package runs on a builder and the server is idle. Then it reads the memory use every 0.05 seconds for 10 seconds and uses the median."
    "The memory includes all processes on the server and shared memory. It leaves out files that Linux keeps in memory."
    "The memory use is read shortly after the packages start to wait. The results include memory that a tool keeps after the evaluation, even if it frees this memory later. Memory that a tool only needs for a short time during the evaluation isn't part of the results."
    "Hydra and Gradient store their data in PostgreSQL, grey-havens uses MariaDB for Slurm. The caches of these databases fill with the data of the packages and are part of the results. The PostgreSQL cache can use up to 4 GiB. The server of nix-grpc-store also runs its niks3 binary cache with a PostgreSQL database and Garage storage."
    "grey-havens sends all packages of a commit to a builder as one build. The state of the waiting packages is then in the memory of the builder, which this test doesn't measure."
    "Every waiting package has a short .drv file and one dependency from the same commit. Packages with long .drv files or many dependencies can need more memory."
    "Gradient uses its scheduling policy `round-robin`. Its default policy also limits the builds to the free CPU cores of a builder. Its worker opens at most 64 connections to Nix on a builder."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer."
  ];
}
