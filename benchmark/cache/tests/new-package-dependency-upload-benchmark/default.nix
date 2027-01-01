# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  packageCount = 500;
  packageSizeKib = 8;
  networkDelayMs = 20;
in
{
  name = "Upload Packages With Dependencies Test";
  description = "Upload ${toString packageCount} new packages of ${toString packageSizeKib} KiB with one command, over a network with a delay of ${toString networkDelayMs} ms. In one case, the packages don't need each other. In the other case, they have 50 levels and each package needs all 10 packages of the level below. The results show how much longer an upload takes because of the dependencies.";
  steps = [
    (builtins.toFile "dependency_upload_constants.py" ''
      PACKAGE_COUNT = ${toString packageCount}
      PACKAGE_SIZE_KIB = ${toString packageSizeKib}
      NETWORK_DELAY_MS = ${toString networkDelayMs}
    '')
    ../../cache_benchmark_setup.py
    ../../package_cache_steps.py
    ./dependency_upload_steps.py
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
      configuration.environment.etc."random-text-dependency-packages.nix".source =
        ../../random_text_dependency_packages.nix;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "uploading-new-packages";
    metric = "upload_packages_in_50_levels_seconds";
    includesEvaluation = false;
  };
  metrics = {
    upload_packages_in_50_levels_seconds.relevanceDescription = "Programs need libraries and these need other libraries. Some tools upload a package only after all packages that it needs, so nobody can find an incomplete program in the cache. This can take time at every level.";
    upload_packages_without_dependencies_seconds.relevanceDescription = "The same number of packages, but no package needs another. The difference to the time with 50 levels shows how much time the tool needs for the levels.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 8;
  knownLimits = [
    "Every measurement uploads new packages in 5 rounds. The results are medians. All machines are idle before each upload."
    "One more package needs all packages of the highest level, or all ${toString packageCount} packages in the case without levels. The upload command gets only this package and finds the others itself."
    "Every upload command starts without saved data from earlier commands, like on a new CI machine. The time includes the start of the command and the connection. harmonia also logs in over SSH every time. The other tools use an access token or key from before the measurement."
    "Every answer from the network takes ${toString networkDelayMs} ms longer. The delay applies to all data that the client sends to the server and to the S3 storage. The network between the server and the storage has no additional delay. No data gets lost and the bandwidth is not limited."
    "The content is random text in which every line appears twice. It compresses to about 30% of its size, similar to real programs. attic and harmonia send the packages without compression."
    "Every tool uses its default number of uploads at the same time: 5 for attic, 30 for niks3, up to 32 requests for Gradient and one per CPU core for nix-s3-direct, which makes 4. A tool with few uploads at the same time is already slower without dependencies, so its difference between both cases is smaller."
    "Gradient uploads a package only after all packages that it needs. nix-s3-direct does the same for the metadata of the packages and harmonia sends all packages in this order without waiting for answers. niks3 and attic don't use this order. During their uploads, a client can find a package whose dependencies are still missing."
    "The time ends when the upload command ends. The test then checks that the cache offers all packages."
    "The connections use no TLS. HTTPS needs more time for every new connection."
    "harmonia has no upload. The client copies packages with Nix over SSH into the Nix store of the server."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient limits the requests of each client address by default. The benchmark raises this limit to 1,000,000 requests per second."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
