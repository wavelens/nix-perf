# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Many Files Package Test";
  description = "Upload and download one package with 56,000 small files, the source code of nixpkgs. A second package holds the same amount of data in a single file. The difference is the time that the cache and the client spend on the number of files.";
  steps = [
    ../../cache_benchmark_setup.py
    ./many_files_package_steps.py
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
      configuration.environment.etc.nixpkgs-source.source = "${pkgs.path}";
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "uploading-new-packages";
    metric = "upload_many_files_seconds";
    includesEvaluation = false;
  };
  metrics = {
    upload_many_files_seconds = {
      relevanceDescription = "Source code, node_modules folders, fonts and documentation are packages with many small files. Other machines can use them only after this upload.";
    };
    upload_one_file_seconds = {
      relevanceDescription = "The same amount of data in a single file. If the package with many files takes much longer, the number of files slows down the upload.";
    };
    download_many_files_seconds = {
      relevanceDescription = "Decides how long a machine waits for source code, node_modules folders and other packages with many small files.";
    };
    download_one_file_seconds = {
      relevanceDescription = "The same amount of data in a single file. If the package with many files takes much longer, the number of files slows down the download.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "Both packages are about 200 MiB. The single file is the source code of nixpkgs in the archive format of Nix, so the data and its compression are almost the same as in the package with many files."
    "The benchmark adds a different line before every 20th line of each file for each package and each round, so attic finds almost no equal parts in its storage."
    "Every tool uploads and downloads 4 different packages of each kind. The results are the median. The package with many files goes first in every second round."
    "The time includes the work on the client. During the download, Nix writes 56,000 files, which takes almost the same time with every tool. During the upload, the client of the tool reads them."
    "The client downloads into an empty Nix store in memory, so its disk doesn't matter. Before each download, the cache software, its database and the S3 storage restart and the file caches inside the server and the storage are emptied."
    "harmonia has no upload. The client copies the package with Nix over SSH into the Nix store of the server. The server stores separate files and reads them one after another for each download. Its file caches are empty, so a server that recently used the same package can be much faster. attic stores many compressed parts of a package and the other tools store one compressed archive."
    "With niks3 and nix-s3-direct, the client downloads packages directly from the S3 storage."
    "nix-s3-direct uses zstd like Gradient and niks3, because the default of Nix is the slower xz."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
    "All virtual machines run on the same computer. The results don't include the limits of a real network."
  ];
}
