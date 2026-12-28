# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Same Package Upload Test";
  description = "8 machines upload the same 301 new packages to a binary cache at the same moment. In other rounds, each machine uploads its own packages. The results show how a cache handles packages that arrive several times at once.";
  steps = [
    ../../cache_benchmark_setup.py
    ./same_package_upload_steps.py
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
      machineCount = 8;
      cpuCores = 2;
      memoryMiB = 4 * 1024;
      diskMiB = 16 * 1024;
      configuration.environment.etc."random-text-dependency-packages.nix".source =
        ../../random_text_dependency_packages.nix;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    seconds_until_8_machines_upload_same_packages_to_cache = {
      relevanceDescription = "CI jobs for the same commit often build the same new packages and upload them at the same time. This value is the time that all of these jobs spend waiting for the upload.";
    };
    seconds_until_8_machines_upload_different_packages = {
      relevanceDescription = "The comparison for the uploads of the same packages: the cache handles the same number of commands, but no package twice. If both values are equal, the cache gains nothing from the packages being the same.";
    };
    package_upload_copies = {
      unit = "copies/package";
      relevanceDescription = "Every copy costs network traffic and time, although the cache needs only one. 1 means that the machines send every package once in total, 8 means that every machine sends all packages.";
    };
    upload_command_success_percent = {
      unit = "%";
      better = "higher";
      relevanceDescription = "A failed upload stops the CI job or makes it start the upload again. Some caches had database errors when several machines uploaded the same packages.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 12;
  knownLimits = [
    "Every measurement has 20 rounds with the same packages and 10 rounds with different packages in a fixed mixed order. The times are the medians. All machines are idle before every round."
    "All machines start their upload within 0.5 seconds. CI jobs often start some seconds apart and later jobs can then skip packages that the cache already has. The test shows the worst case."
    "A failed upload command starts again at once, up to 5 commands per machine. The time and data of every command count toward the results. The share of successful commands includes the rounds with different packages. A failure of the fifth command makes the measurement fail."
    "Errors that need an exact order of events are rare. A cache without errors in this test can still have them."
    "Some upload programs retry failed requests themselves. The test counts only errors that end the upload command."
    "The copies sent per package are the bytes that all machines send for the same packages, divided by the bytes that one machine sends for its own packages. They include requests and repeated uploads."
    "Each package set has 250 packages of 8 KiB and 50 packages of 256 KiB in 10 levels of dependencies below one package. The content is random text in which every line appears twice. All tools compress it to about 30% of its size, similar to real programs."
    "The network has no additional delay and no bandwidth limit, so sending a package several times costs little time in this test. With a slow connection, it costs more."
    "Every upload starts without saved data from earlier uploads, like on a new CI machine."
    "harmonia has no upload. The machines copy the packages with Nix over SSH into the Nix store of the server."
    "nix-s3-direct uploads directly to the S3 storage. No server can stop it from sending a package several times."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Every tool compresses packages with its own default settings. nix-s3-direct uses zstd like Gradient and niks3, because the default of Nix is the slower xz."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
    "All virtual machines run on the same computer."
  ];
}
