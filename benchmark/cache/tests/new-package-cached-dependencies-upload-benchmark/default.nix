# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  levelCount = 100;
  packagesPerLevel = 20;
  dependenciesPerPackage = 5;
  dependencyCount = levelCount * packagesPerLevel;
  packageSizeKib = 8;
  uploadsPerRound = 10;
  networkDelayMs = 20;
in
{
  name = "Upload With Cached Dependencies Test";
  description = "Upload one new package of ${toString packageSizeKib} KiB, over a network with a delay of ${toString networkDelayMs} ms. In one case, it needs ${toString dependencyCount} other packages that the cache already has. In the other case, it needs no other package. The results show how much time an upload needs to find out that nothing else is missing.";
  steps = [
    (builtins.toFile "cached_dependency_constants.py" ''
      LEVEL_COUNT = ${toString levelCount}
      PACKAGES_PER_LEVEL = ${toString packagesPerLevel}
      DEPENDENCIES_PER_PACKAGE = ${toString dependenciesPerPackage}
      UPLOADS_PER_ROUND = ${toString uploadsPerRound}
      PACKAGE_SIZE_KIB = ${toString packageSizeKib}
      NETWORK_DELAY_MS = ${toString networkDelayMs}
    '')
    ../../cache_benchmark_setup.py
    ./cached_dependency_upload_steps.py
  ];
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 32 * 1024;
      diskMiB = 32 * 1024;
    };
    storage = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
      configuration = storage.garageSettings { storageVmDelayMs = 0; };
    };
    client = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 16 * 1024;
      configuration.environment.etc = {
        "random-text-dependency-packages.nix".source = ../../random_text_dependency_packages.nix;
        "text-packages-with-dependencies.nix".source = ./text_packages_with_dependencies.nix;
      };
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "uploading-known-packages";
    metric = "upload_with_cached_dependencies_ms";
    includesEvaluation = false;
  };
  metrics = {
    upload_with_cached_dependencies_ms = {
      unit = "ms";
      relevanceDescription = "After a small change, a build often produces only a few new packages. Their many dependencies are already in the cache. The upload program still has to find out what is missing, after every build.";
    };
    upload_new_package_without_dependencies_ms = {
      unit = "ms";
      relevanceDescription = "The same upload for a package that needs no other package. The difference to the time with cached dependencies shows how much time the tool needs for the dependencies.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 8;
  knownLimits = [
    "Every measurement has 5 rounds for both cases, in changing order. A round uploads ${toString uploadsPerRound} new packages, one after another, each with its own command. Its value is the average time per command. The results are the medians of the rounds. All machines are idle before each round."
    "The dependencies have ${toString levelCount} levels with ${toString packagesPerLevel} packages each. Each dependency needs ${toString dependenciesPerPackage} packages of the level below, about as many as in a typical NixOS system. A new package needs the ${toString packagesPerLevel} packages of the highest level directly and all others indirectly. The cache gets them before the measurement. Real programs have fewer levels and less regular dependencies."
    "The upload command gets only the new package. Every tool reads the list of its dependencies from the Nix database of the client. This time counts."
    "Every upload command starts without saved data from earlier commands, like on a new CI machine. The time includes the start of the command and the connection. harmonia also logs in over SSH every time. The other tools use an access token or key from before the measurement."
    "Every answer from the network takes ${toString networkDelayMs} ms longer. The delay applies to all data that the client sends to the server and to the S3 storage. The network between the server and the storage has no additional delay. No data gets lost and the bandwidth is not limited."
    "The content is random text in which every line appears twice. attic and harmonia send the packages without compression."
    "The time ends when the upload command ends. The test then checks that the cache offers the first and the last package of the round with all dependencies."
    "The connections use no TLS. HTTPS needs more time for every new connection."
    "harmonia has no upload. The client copies packages with Nix over SSH into the Nix store of the server."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient limits the requests of each client address by default. The benchmark raises this limit to 1,000,000 requests per second."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
