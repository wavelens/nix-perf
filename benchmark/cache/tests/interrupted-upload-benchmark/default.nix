# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Interrupted Upload Test";
  description = "An upload of 501 new packages to a binary cache is killed after it has sent half of the data. Then the same upload starts again. The results show how much data is sent a second time and how long the second upload takes.";
  steps = [
    ../../cache_benchmark_setup.py
    ./interrupted_upload_steps.py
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
  metrics = {
    sent_copies_with_interruption = {
      unit = "copies of the data";
      relevanceDescription = "CI jobs get canceled, reach their time limit or lose their machine during an upload. This value counts how often both uploads together send the data. 1 means that the second upload sends only what is missing, 1.5 means that it sends everything again.";
    };
    upload_seconds_after_interruption.relevanceDescription = "The next CI job has to wait this long for the rest of the upload.";
    upload_seconds_without_interruption.relevanceDescription = "The comparison for the upload after an interruption: the same number of new packages in one upload. If both times are equal, the interrupted upload has saved nothing.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "Every measurement has 5 rounds. Each round uploads one package set without interruption and then a different set of the same size with an interruption. The results are the medians."
    "SIGKILL ends the upload, so the upload program can't clean up. Many CI systems first ask a job to stop, but the test doesn't measure that."
    "The second upload starts when all machines are idle again. The cache then has finished all work on the data that has already arrived."
    "Every upload starts without saved data from earlier uploads, like on a new CI machine."
    "The amount of data is all bytes that the client sends to the server and the S3 storage, including requests and repeated network packets. Every tool is compared with its own complete upload. The upload can send a little more than half of the data before it ends."
    "Each package set has 250 packages of 1 MiB, 250 packages of 256 KiB and one small package that needs all others. They have 10 levels of dependencies. Packages that were only partly sent have to be sent again, so an interrupted upload of a few large packages loses more. Tools that send more packages at the same time by default also lose more."
    "The content is random text in which every line appears twice. It compresses to about 30% of its size, similar to real programs. attic and harmonia send the packages without compression."
    "The network has no additional delay and no bandwidth limit. With a slow connection, sending data again costs more time."
    "The test doesn't check how long a cache keeps the data of an interrupted upload."
    "harmonia has no upload. The client copies the packages with Nix over SSH into the Nix store of the server."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Every tool compresses packages with its own default settings. nix-s3-direct uses zstd like Gradient and niks3, because the default of Nix is the slower xz."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
    "All virtual machines run on the same computer."
  ];
}
