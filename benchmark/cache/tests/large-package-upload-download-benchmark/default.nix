# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Large Package Upload and Download Test";
  description = "Upload and download one package with a single file of 2 GiB. The file contains the files of real programs and libraries.";
  resultVersion = 2;
  steps = [
    ../../cache_benchmark_setup.py
    ./large_package_upload_download_steps.py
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
      diskMiB = 32 * 1024;
      configuration.environment = {
        etc = import ../../large_test_package_links.nix { inherit pkgs lib; };
        systemPackages = [ pkgs.openssl ];
      };
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "uploading-new-packages";
    metric = "upload_mib_per_second";
    includesEvaluation = false;
  };
  metrics = {
    upload_mib_per_second = {
      relevanceDescription = "Uploads of compilers, disk images and other large packages depend on this speed. Other machines can use a new build only after its upload.";
      unit = "MiB/s";
      better = "higher";
    };
    download_mib_per_second = {
      relevanceDescription = "Decides how long every machine waits for compilers, disk images and other large packages.";
      unit = "MiB/s";
      better = "higher";
    };
    upload_cpu_seconds_per_gib = {
      unit = "s/GiB";
      relevanceDescription = "Uploads use CPU time on the source machine, the cache server, or both. Builds and other uploads can't use that time.";
    };
    download_cpu_seconds_per_gib = {
      unit = "s/GiB";
      relevanceDescription = "A high CPU use slows down small machines and limits how many downloads a cache server can handle at once.";
    };
    download_percent_of_package_size = {
      unit = "%";
      relevanceDescription = "Smaller downloads are faster on slow connections and lower the network costs of the cache.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 8;
  knownLimits = [
    "The speeds are the size of the package before compression divided by the time. Every tool compresses with its own default settings. The result in percent shows how much data the client received compared to the size of the package."
    "Gradient refuses uploads above 512 MiB by default. The benchmark raises this limit to 4 GiB with the setting `nar.maxUploadSize`."
    "nix-s3-direct uses zstd like Gradient and niks3, because the default of Nix is the slower xz."
    "The processor time covers the client, the server and the S3 storage, because some tools compress on the client and others on the server. It includes the work that follows the upload."
    "The file consists of files from Firefox, GIMP and other programs in a random order. attic stores equal parts only once, so repeated parts make its upload faster."
    "The upload speed is limited by the upload program of the tool. The download uses Nix for every tool, so the client does the same work for each of them except for the compression format."
    "Before each download, the cache software, its database and the S3 storage restart and the file caches inside the server and the storage are emptied."
    "The client downloads the package 3 times into an empty Nix store in memory, so its disk doesn't matter. The results are the median. The package is uploaded only once, because attic would find most parts of a second package in its storage."
    "Clients of niks3 and nix-s3-direct read directly from the S3 storage. attic and Gradient send the package through their own server."
    "harmonia has no upload. The client copies the package with Nix over SSH into the Nix store of the server."
    "One client transfers one package at a time. The results say nothing about many clients at the same time."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
    "All virtual machines run on the same computer. The results don't include the limits of a real network."
  ];
}
