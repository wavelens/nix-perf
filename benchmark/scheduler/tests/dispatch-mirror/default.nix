# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  packageCount ? 32,
  ...
}:
let
  inherit (pkgs.stdenv.hostPlatform) system;
  graph = lib.importJSON (lib-perf.mirrorGraph.graphFile system packageCount);
in
{
  name = "Dispatch Mirror Test";
  description = "Build the real dependency graph of 32 large packages (the Linux kernel, Firefox, GHC, LLVM, GCC, Rust and more) from the bootstrap tools up. Every package of the graph finishes immediately.";
  resultVersion = 2;
  steps = ../../mirror_steps.py;
  build = lib-perf.mirrorGraph.mkMirrorGraphRoot {
    inherit graph system;
    salt = "";
  };
  flake = lib-perf.writeBenchmarkMirrorRepo { inherit pkgs packageCount; };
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
      relevanceDescription = "A real package set is not a regular grid: a few packages have many dependents, long chains limit how many packages can build at the same time and some packages have more than 100 dependencies. If the CI system starts builds more slowly than the builders finish them, builders have nothing to do.";
    };
    milliseconds_per_build_including_evaluation = {
      unit = "ms/build";
      relevanceDescription = "Shows the whole wait after a commit, from the start of the evaluation to the last finished build.";
    };
    seconds_total = {
      unit = "s";
      relevanceDescription = "The time from the release of the builders to the last finished package of the graph.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 20;
  sizes = lib.genAttrs [ "small" "full" ] (_: {
    machineSets = 3;
    inputsPerMachineSet = 1;
    repetitions = 1;
  });
  knownLimits = [
    "The graph is the real one of nixpkgs for these packages: ${toString graph.derivations} packages with ${toString graph.dependencies_total} dependencies between them in ${toString graph.layers} layers on ${system}. The largest layer has ${toString graph.largest_layer} packages and one package has ${toString graph.most_dependencies_of_one_derivation} dependencies. Downloads of source code are packages of the graph too."
    "The packages do no work, so the results say nothing about real builds. Every package gets a fresh salt, so no tool finds a result of an earlier measurement."
    "The time per build starts after the evaluation of the flake. The time that includes the evaluation also covers all requests to the remote binary cache."
    "Every tool asks one remote binary cache for each package. This cache is a mock-up without packages and always answers 404. 1% of its answers take 1 second and the others 20 to 81 milliseconds, 60 on average. The delay depends only on the package, so it is the same for every tool."
    "Hydra and Gradient ask the remote binary cache before the time starts, Nix, nix-grpc-store, tribuchet and grey-havens ask it after that. Only the result that includes the evaluation compares this fairly."
    "All builders are connected before the time starts. Gradient and grey-havens can pause builders. Hydra can't, so the benchmark sets a load limit that no builder can meet and lifts it at the start."
    "The measured time includes loading the dependency graph for Nix, nix-grpc-store and tribuchet. Hydra and Gradient load the graph before."
    "Every builder can build 32 packages at the same time with 2 CPU cores, which makes 512 on all builders. Gradient uses its scheduling policy `round-robin`."
    "grey-havens builds the graph of a flake as one Slurm job on one builder (the whole-graph mode of its nsh plugin), so this test uses one of the 16 builders for it."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
