# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  largeTextKiB = 1024;
  smallTextKiB = 1;
  buildsPerChain = 16;
in
{
  name = "Dispatch Speed Test with Large Package Text";
  description = "Build small packages with ${toString largeTextKiB} KiB or ${toString smallTextKiB} KiB of text in their .drv file. The results show the time per build.";
  steps = [
    ../../build_start_interval_steps.py
    ./large_text_steps.py
  ];
  flake = lib-perf.writePackageTextChainJobFlakeRepo {
    inherit pkgs buildsPerChain;
    textKiBPerChain = [
      smallTextKiB
      largeTextKiB
      largeTextKiB
      smallTextKiB
    ];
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
    metric = "milliseconds_per_build_large_text";
    includesEvaluation = false;
  };
  metrics = {
    milliseconds_per_build_large_text = {
      unit = "ms/build";
      relevanceDescription = "Some functions of nixpkgs, such as `importNpmLock`, copy a whole `package-lock.json` into the .drv file of a package. A scheduler has to read this text and get it to the builder.";
    };
    milliseconds_per_build_small_text = {
      unit = "ms/build";
      relevanceDescription = "The same builds with little text. The difference to the time with large texts is the additional waiting time that the texts cause.";
    };
  };
  timeoutSeconds = 4 * 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "Every commit has 4 chains of ${toString buildsPerChain} packages with small, large, large and small texts, so a tool that becomes slower or faster over time doesn't change the comparison. Every package depends on the package before it, so only one package builds at a time. Every package writes its start time. The results are the average times between two starts. Every measurement does this 7 times and uses the median."
    "Most packages contain only a few KiB of text. A `package-lock.json` of a large web application often has 1 MiB or more."
    "The text is a generated `package-lock.json`. Every package adds its own first line, so every .drv file is different. The build gets the text as a file, because Linux doesn't allow such a large environment variable."
    "The time between two starts includes all work for one build, for example copying the tiny result of the package before it and writing the text to the build folder. The results don't show these parts separately. For nix-grpc-store, this includes the upload of the result to its niks3 binary cache on the server."
    "Work before the first build doesn't count, for example the evaluation. If a tool sends .drv files to a builder or saves them in its binary cache before that, the results don't show it."
    "grey-havens reserves the builder once for all packages of a flake. Slurm does nothing between two builds."
    "Hydra looks for free builders every second, not every 120 seconds. Hydra waits at least 0.5 seconds between two rounds of starting builds. Work that fits into this wait doesn't make its builds slower."
    "Gradient uses its scheduling policy `round-robin`. Its default policy also limits the builds to the free CPU cores of a builder. Its worker opens at most 64 connections to Nix on a builder. The default of 304 for 32 packages can need more memory than a builder has."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
