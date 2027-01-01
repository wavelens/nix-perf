# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Storage Needed After Rebuilds Test";
  description = "Upload many packages with a total size of 1 GiB to a binary cache. Then upload three rebuilds of all these packages. The rebuilds differ only in the store paths inside the files. The results show the storage needed for the first upload and the additional storage for each rebuild.";
  steps = [
    ../../cache_benchmark_setup.py
    ./upload_rebuild_and_read_storage_steps.py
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
        etc = import ../../large_test_package_links.nix { inherit pkgs lib; } // {
          "rewrite-store-paths.py".source = ./rewrite_store_paths.py;
        };
        systemPackages = [
          pkgs.openssl
          pkgs.python3
        ];
      };
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "memory-and-storage";
    metric = "first_upload_stored_percent_of_uncompressed_package_size";
    includesEvaluation = false;
  };
  metrics = {
    first_upload_stored_percent_of_uncompressed_package_size = {
      unit = "%";
      relevanceDescription = "Decides the storage costs of packages that the cache sees for the first time.";
    };
    rebuild_extra_stored_percent_of_uncompressed_package_size = {
      unit = "%";
      relevanceDescription = "An update of a basic package such as glibc rebuilds thousands of packages with almost the same content. This value decides how much storage each of these updates needs.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "The packages come from the dependencies of Firefox, GIMP and 4 other programs, in a random order until they have 1 GiB. Every rebuild has a new name and a new hash in each store path inside the files and links. Everything else is the same."
    "Other changes, like a new compiler, change more than store paths. Then attic finds fewer equal parts and its advantage is smaller. The other tools store a changed package completely in both cases."
    "The packages don't depend on each other in the Nix database, because Nix doesn't know the new store paths inside them."
    "Storage is the size of all objects in the S3 bucket plus the folders on the server that contain packages. The tool's database doesn't count."
    "attic splits packages of 64 KiB or more into parts and stores equal parts only once. This saves storage, but a download needs more requests. This test doesn't measure the download speed."
    "Some packages, like fonts, contain no store paths and are the same in every rebuild. attic, niks3 and nix-s3-direct store them once. Gradient and harmonia store them again."
    "Every tool compresses with its own default settings. nix-s3-direct uses zstd like Gradient and niks3, because the default of Nix is the slower xz."
    "harmonia serves the uncompressed Nix store of the server. The option `auto-optimise-store` of Nix can store equal files only once. It is off, like by default."
    "Garage can store identical parts of objects once on disk. The results don't include this saving. They use the object size from S3 instead."
    "File size is the length of a file. Disk usage is different, because files live in disk blocks. Many small files can use more space than their combined size. Harmonia's uncompressed packages are one example."
  ];
}
