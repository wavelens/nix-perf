# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  packageCount = 500;
  packageSizeKib = 8;
  storageDelayMs = 20;
in
{
  name = "Upload Packages Slow S3 Test";
  description = "Upload ${toString packageCount} new packages of ${toString packageSizeKib} KiB with one command. In some rounds, the S3 storage answers ${toString storageDelayMs} ms later, like a storage in another data center. The results show how much longer the upload takes with this storage. harmonia and gradient-file don't use it.";
  steps = [
    (builtins.toFile "slow_storage_upload_constants.py" ''
      PACKAGE_COUNT = ${toString packageCount}
      PACKAGE_SIZE_KIB = ${toString packageSizeKib}
      STORAGE_DELAY_MS = ${toString storageDelayMs}
    '')
    ../../cache_benchmark_setup.py
    ../../package_cache_steps.py
    ./slow_storage_upload_steps.py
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
    metric = "upload_with_storage_delay_seconds";
    includesEvaluation = false;
  };
  metrics = {
    upload_with_storage_delay_seconds.relevanceDescription = "Many caches use S3 storage of another provider or in another data center. A cache that sends several requests for each package, one after another, needs much more time with such a storage.";
    upload_without_storage_delay_seconds.relevanceDescription = "The same upload with a storage in the same network. The difference to the time with the delay shows how much longer the upload takes because of the delay.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 8;
  knownLimits = [
    "Every measurement uploads new packages in 5 rounds with the delay and 5 rounds without it, in turns. The results are medians. All machines are idle before each upload."
    "The packages don't need each other. One more package needs all ${toString packageCount} packages. The upload command gets only this package and finds the others itself."
    "The delay applies to everything that the S3 storage sends, to the server and to the client. The network between the client and the server has no additional delay. No data gets lost and the bandwidth is not limited."
    "With Gradient and attic, the client sends the packages to the server and the server writes them to the storage. With niks3 and nix-s3-direct, the client writes them directly to the storage. All four wait for the storage."
    "harmonia and gradient-file don't use the S3 storage. Both of their results should be the same."
    "Every upload command starts without saved data from earlier commands, like on a new CI machine. The time includes the start of the command and the connection. With niks3 and nix-s3-direct, this includes new connections to the storage."
    "Every tool uses its default number of uploads at the same time: 5 for attic, 30 for niks3, up to 32 requests for Gradient and one per CPU core for nix-s3-direct, which makes 4. More uploads at the same time hide more of the delay."
    "The time ends when the upload command ends. The test then checks that the cache offers all packages."
    "The content is random text in which every line appears twice. It compresses to about 30% of its size, similar to real programs. attic and harmonia send the packages without compression."
    "The connections use no TLS. HTTPS needs more time for every new connection."
    "harmonia has no upload. The client copies packages with Nix over SSH into the Nix store of the server."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient limits the requests of each client address by default. The benchmark raises this limit to 1,000,000 requests per second."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
