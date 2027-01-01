# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  slowDownloadCount = 250;
  slowDownloadKiBPerSecond = 64;
  slowPackageMiB = 256;
  smallPackageCount = 3000;
in
{
  name = "Slow Clients Download Test";
  description = "One machine downloads ${toString smallPackageCount} small packages from a binary cache while ${toString slowDownloadCount} downloads with a slow internet connection are open. In other rounds, these downloads have already ended. If both times are equal, slow clients don't slow down the others.";
  steps = [
    (builtins.toFile "slow_download_settings.py" ''
      SLOW_DOWNLOAD_COUNT = ${toString slowDownloadCount}
      SLOW_DOWNLOAD_KIB_PER_SECOND = ${toString slowDownloadKiBPerSecond}
      SLOW_PACKAGE_MIB = ${toString slowPackageMiB}
      SMALL_PACKAGE_COUNT = ${toString smallPackageCount}
    '')
    ../../cache_benchmark_setup.py
    ./slow_download_steps.py
  ];
  machines = {
    server = {
      cpuCores = 8;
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
      machineCount = 2;
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 16 * 1024;
      configuration.environment.systemPackages = [ pkgs.openssl ];
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "many-clients";
    metric = "download_seconds_with_250_slow_downloads";
    includesEvaluation = false;
  };
  metrics = {
    download_seconds_with_250_slow_downloads.relevanceDescription = "Developers with a slow connection keep their downloads open for a long time. A cache that reserves a thread, a database connection or memory for each of them makes builders and other developers wait, although its processor and network have little to do.";
    download_seconds_without_slow_downloads.relevanceDescription = "The same download while nobody else uses the cache. The difference to the time with slow downloads is the time that other users lose because of slow clients.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = [
    "Every measurement has 5 rounds with slow downloads and 5 rounds without, in turns. The results are the medians."
    "Before each round, the cache software, its database and the S3 storage restart and the file caches inside the server and the storage are emptied. Then the slow downloads start. In the rounds without slow downloads, they stop 10 seconds before the time starts, so the cache has done the same work in all rounds."
    "Each slow download reads ${toString slowDownloadKiBPerSecond} KiB per second of the same package with ${toString slowPackageMiB} MiB of random data. All of them together need only ${
      toString (slowDownloadCount * slowDownloadKiBPerSecond / 1024)
    } MiB per second. 10 machines with the 25 connections that Nix opens by default have ${toString slowDownloadCount} downloads."
    "The slow downloads come from the program curl, with the address that the cache gives to Nix and the same compression settings. The time starts when all of them have received data for at least 10 seconds. The measurement fails if one of them ends before the fast download is finished, or if one of them gets less than half of its speed."
    "The fast machine downloads ${toString smallPackageCount} packages of 3 KB without dependencies with `nix-store --realise` and the default settings of Nix. Its empty Nix store is in memory, so its disk doesn't matter."
    "Clients of niks3 and nix-s3-direct read directly from the S3 storage, so their results show how Garage handles slow downloads. attic sends the large package of the slow downloads through its own server, but tells clients to read the small packages directly from the S3 storage. Gradient sends all packages through its own server. harmonia sends them from the Nix store of its server and compresses them again for each download."
    "The web server nginx runs in front of Gradient, because its NixOS module sets it up. It passes the packages on without saving them first, so Gradient still has to keep all slow downloads open. The other tools have no web server in front."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "The S3 storage is Garage on one machine. A provider like AWS S3 can keep many more connections open."
    "All virtual machines run on the same computer and the network has almost no delay."
  ];
}
