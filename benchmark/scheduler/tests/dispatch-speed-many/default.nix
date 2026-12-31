# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  depth ? 100,
  ...
}:
let
  graph = {
    breadth = 100;
    inherit depth;
    sharedBottomLayerCount = depth / 2;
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
  repositoryNames = lib.genList (index: "flake${toString (index + 1)}") repositoryCount;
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
      memoryMiB = 4 * 1024;
      diskMiB = 32 * 1024;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "overhead-per-build";
    metric = "milliseconds_per_build";
    includesEvaluation = false;
  };
  metrics = {
    milliseconds_per_build = {
      unit = "ms/build";
      relevanceDescription = "CI systems build many projects at the same time. If the CI system starts builds more slowly than the builders finish them, builders have nothing to do.";
    };
    milliseconds_per_build_including_evaluation = {
      unit = "ms/build";
      relevanceDescription = "Shows the whole wait after a commit, from the start of the evaluation to the last finished build.";
    };
  };
  timeoutSeconds = 3 * 24 * 3600;
  expectedMeasurementMinutes = 3 * 60;
  sizes = lib.genAttrs [ "small" "full" ] (_: {
    machineSets = 3;
    inputsPerMachineSet = 1;
    repetitions = 1;
  });
  knownLimits = [
    "The time per build starts after the evaluation of all flakes. The time that includes the evaluation also covers all requests to the remote binary cache."
    "Every tool asks one remote binary cache for each package. This cache is a mock-up without packages and always answers 404. 1% of its answers take 1 second and the others 20 to 81 milliseconds, 60 on average. The delay depends only on the package, so it is the same for every tool. The cache uses HTTPS and HTTP/2. Every tool keeps its default number of parallel requests to it, and these defaults differ."
    "Hydra and Gradient ask the remote binary cache before the time starts, Nix, nix-grpc-store, tribuchet and grey-havens ask it after that. Only the result that includes the evaluation compares this fairly."
    "The tools evaluate a different number of flakes at the same time. Hydra evaluates 4 and Gradient 1, which are their defaults. Nix, nix-grpc-store, tribuchet and grey-havens have no default for this, so the benchmark evaluates one flake after the other. This changes only the result that includes the evaluation."
    "All builders are connected before the time starts. Gradient and grey-havens can pause builders. Hydra can't, so the benchmark sets a load limit that no builder can meet and lifts it at the start."
    "The measured time includes loading the dependency graph for Nix, nix-grpc-store and tribuchet. For nix-grpc-store, it also includes the upload of every .drv file and every result to its niks3 binary cache on the server. Hydra and Gradient load the graph before."
    "Hydra looks for free builders every second, not every 120 seconds. Otherwise the first build could start up to 120 seconds late. Its time still includes a wait of up to 1 second."
    "Every builder can build 32 packages at the same time with 2 CPU cores, which makes 512 on all builders."
    "Gradient uses its scheduling policy `round-robin`. Its default policy also limits the builds to the free CPU cores of a builder. Its worker opens at most 64 connections to Nix on a builder. The default of 304 for 32 packages can need more memory than a builder has."
    "grey-havens asks Slurm for the state of its job in growing intervals of up to 6.4 seconds. The job waits for the start of the time, so up to 6.4 seconds of the result can be this wait. The 32 jobs run in two groups on the 16 builders, so this wait can happen twice. Slurm looks for waiting jobs every second instead of its defaults of 30 and 60 seconds."
    "The packages do no work, so the results say nothing about real builds."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "grey-havens builds the graph of each flake as one Slurm job on one builder (the whole-graph mode of its nsh plugin): 32 jobs on 16 builders, one at a time per builder. Its time includes the walk of the graphs over SSH after the reservations and the copy of the finished closures back to the server; Hydra and Gradient have the graphs in their database before the start."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
