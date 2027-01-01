# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  levelCount = 10;
  packagesPerLevel = 100;
  packageSizesKib = [
    2048
    512
    128
    32
    8
    8
    8
    8
    8
    8
  ];
  packageCount = levelCount * packagesPerLevel;
  largePackageMiB = 48;
  roundCount = 5;
  secondsBeforeDownload = 5;
  maxDownloadSeconds = 22;
  uploadsPerSecond = 4;
  maxRunningUploads = 16;
  totalMiB =
    packageCount / builtins.length packageSizesKib * lib.foldl' builtins.add 0 packageSizesKib / 1024;
in
{
  name = "Download During Uploads Test";
  description = "One machine downloads a package with ${toString packageCount} dependencies from a binary cache while another machine uploads ${toString uploadsPerSecond} new packages of ${toString largePackageMiB} MiB per second. In other rounds, nobody uploads. If both times are equal, uploads don't slow down downloads.";
  steps = [
    (builtins.toFile "download_package_settings.py" ''
      LEVEL_COUNT = ${toString levelCount}
      PACKAGES_PER_LEVEL = ${toString packagesPerLevel}
      PACKAGE_SIZES_KIB = (${lib.concatMapStringsSep ", " toString packageSizesKib})
      LARGE_PACKAGE_MIB = ${toString largePackageMiB}
      UPLOADS_PER_SECOND = ${toString uploadsPerSecond}
      MAX_RUNNING_UPLOADS = ${toString maxRunningUploads}
      ROUND_COUNT = ${toString roundCount}
      SECONDS_BEFORE_DOWNLOAD = ${toString secondsBeforeDownload}
      MAX_DOWNLOAD_SECONDS = ${toString maxDownloadSeconds}
    '')
    ../../cache_benchmark_setup.py
    ./large_upload_steps.py
  ];
  machines = {
    server = {
      cpuCores = 8;
      memoryMiB = 32 * 1024;
      diskMiB = 48 * 1024;
    };
    storage = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 48 * 1024;
      configuration = storage.garageSettings { storageVmDelayMs = 0; };
    };
    client = {
      machineCount = 2;
      cpuCores = 8;
      memoryMiB = 16 * 1024;
      diskMiB = 48 * 1024;
      configuration.environment = {
        systemPackages = [ pkgs.openssl ];
        etc."random-text-dependency-packages.nix".source = ../../random_text_dependency_packages.nix;
      };
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "many-clients";
    metric = "download_seconds_during_large_uploads";
    includesEvaluation = false;
  };
  metrics = {
    download_seconds_during_large_uploads.relevanceDescription = "Build machines upload new packages during the whole working day. If the cache compresses, checks or saves them with the same processor and disk that serve the downloads, developers and other builds wait longer for their packages.";
    download_seconds_without_uploads.relevanceDescription = "The same download while nobody else uses the cache. The difference to the time during uploads is the time that downloads lose because of uploads.";
    uploaded_mib_per_second_during_download = {
      unit = "MiB/s";
      better = "higher";
      relevanceDescription = "A cache can also protect its downloads by making the uploads wait. This value shows how much the other machine uploaded during the download. ${
        toString (uploadsPerSecond * largePackageMiB)
      } MiB/s means that the cache kept up with all uploads.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = [
    "Every measurement has ${toString roundCount} rounds with uploads and ${toString roundCount} rounds without, in turns. The results are the medians."
    "Before each round, the cache software, its database and the S3 storage restart and the file caches inside the server and the storage are emptied. Then the uploads run for ${toString secondsBeforeDownload} seconds. In the rounds without uploads, they stop after that and the download starts when all machines are idle."
    "The second machine starts ${toString uploadsPerSecond} upload commands per second on a fixed schedule, even if earlier ones are still running. If ${toString maxRunningUploads} commands are running, it waits until one of them has finished and then catches up. Each command uploads one new package without dependencies. Its text is random, but every line appears twice, so compression saves about 60% of the size."
    "The upload speed is the size of the packages without compression. An upload that ran only partly during the download counts with the same part of its size."
    "The second machine has enough new packages for downloads of ${toString maxDownloadSeconds} seconds on average, even if the cache keeps up with all uploads. The measurement fails if no new package is left."
    "The downloaded package and its ${toString packageCount} dependencies have about ${toString totalMiB} MiB in total, in ${toString levelCount} levels. The packages have between ${
      toString (lib.foldl' lib.min 2048 packageSizesKib)
    } KiB and ${
      toString (lib.foldl' lib.max 0 packageSizesKib / 1024)
    } MiB. The Nix store of the downloading machine is empty and in memory, so its disk doesn't matter."
    "Clients of niks3 and nix-s3-direct upload to the S3 storage and read from it directly, so their results show how Garage handles both. Gradient sends all packages through its own server. attic receives all uploads with its own server and saves the parts of a package in the S3 storage. It sends large packages itself, but tells clients to read packages below 64 KiB directly from the S3 storage. harmonia receives uploads with Nix over SSH and compresses packages again for each download."
    "Gradient, niks3 and nix-s3-direct compress uploads on the uploading machine. attic compresses them on its server. harmonia saves them without compression."
    "The web server nginx runs in front of Gradient, because its NixOS module sets it up. The other tools have no web server in front."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "The S3 storage is Garage on one machine. A provider like AWS S3 can receive far more uploads at once."
    "All virtual machines run on the same computer. The network between them has almost no delay and no speed limit."
  ];
}
