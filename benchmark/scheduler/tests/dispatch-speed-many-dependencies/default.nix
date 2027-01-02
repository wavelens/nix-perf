# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  dependencyGroupCountsPerChain = [
    0
    10
    50
  ];
in
{
  name = "Dispatch Speed Test with Many Dependencies";
  description = "Build small packages with 0, 1,000 or 5,000 dependencies that the builder already has. The results show the time per build.";
  resultVersion = 2;
  steps = [
    ../../build_start_interval_steps.py
    ./dependency_count_steps.py
  ];
  flake = lib-perf.writeDependencyChainJobFlakeRepo {
    inherit pkgs dependencyGroupCountsPerChain;
    packagesPerDependencyGroup = 100;
    buildsPerChain = 32;
  };
  # 0, 20 and 100 dependencies and 4 builds per chain: the test mode shows whether the run works, not the time per build.
  testMode.flake = lib-perf.writeDependencyChainJobFlakeRepo {
    inherit pkgs dependencyGroupCountsPerChain;
    packagesPerDependencyGroup = 2;
    buildsPerChain = 4;
    metricDependencyCountsPerChain = map (count: count * 100) dependencyGroupCountsPerChain;
  };
  machines = {
    client.memoryMiB = 4 * 1024;
    server = {
      cpuCores = 4;
      memoryMiB = 16 * 1024;
      diskMiB = 32 * 1024;
    };
    builder = {
      cpuCores = 2;
      memoryMiB = 4 * 1024;
      diskMiB = 32 * 1024;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "overhead-per-build";
    metric = "milliseconds_per_build_1000_dependencies";
    includesEvaluation = false;
  };
  metrics = {
    milliseconds_per_build_0_dependencies = {
      unit = "ms/build";
      relevanceDescription = "The time per build that doesn't depend on the number of dependencies. The other two results include this time as well.";
    };
    milliseconds_per_build_1000_dependencies = {
      unit = "ms/build";
      relevanceDescription = "Desktop programs and NixOS systems can have this many dependencies. A CI system checks or sends the whole list for each of these builds.";
    };
    milliseconds_per_build_5000_dependencies = {
      unit = "ms/build";
      relevanceDescription = "Shows how the time per build grows for very large systems. If the additional time grows faster than the number of dependencies, such builds become a problem.";
    };
  };
  timeoutSeconds = 4 * 3600;
  expectedMeasurementMinutes = 35;
  knownLimits = [
    "The benchmark builds the dependencies before the measurement. Then it builds 3 chains of 32 packages, one package after the other. Every package writes its start time. The results are the average times between two starts. Every measurement does this 7 times and uses the median."
    "The time between two starts includes what the tool and Nix do for every build with existing dependencies, for example asking the builder for them and adding them to the sandbox. The results don't show these parts separately. For nix-grpc-store, this includes the upload of the result to its niks3 binary cache on the server."
    "One-time work before the first build doesn't count. grey-havens checks direct dependencies at that point, while Hydra and Gradient load the dependency graph."
    "Packages with 1,000 dependencies have 10 direct dependencies. Packages with 5,000 dependencies have 50. The others are indirect."
    "The chain without dependencies always comes first, then the chain with 1,000 and the chain with 5,000 dependencies. Every package depends on the package before it. In another order, Gradient would also process the dependencies of the earlier chains, even for packages without dependencies."
    "The dependencies are tiny and never copied during the measurement."
    "Only one package builds at a time. The results say nothing about many builds with these dependencies at the same time."
    "grey-havens reserves the builder once for all packages of a flake. Slurm does nothing between two builds."
    "Hydra looks for free builders every second, not every 120 seconds. Hydra waits at least 0.5 seconds between two rounds of starting builds. Work that fits into this wait doesn't make its builds slower."
    "Gradient uses its scheduling policy `round-robin`. Its default policy also limits the builds to the free CPU cores of a builder. Its worker opens at most 64 connections to Nix on a builder. The default of 304 for 32 packages can need more memory than a builder has."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
