# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Concurrent Upload Memory Test";
  description = "Upload 16 packages of 256 MiB to the cache at the same time. The results are the memory that the cache server uses and the additional memory that the uploading machine needs.";
  steps = [
    ../../cache_benchmark_setup.py
    ./concurrent_upload_memory_steps.py
  ];
  machines = {
    server = {
      cpuCores = 4;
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
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 48 * 1024;
      configuration.environment.systemPackages = [ pkgs.openssl ];
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "memory-and-storage";
    metric = "peak_cache_server_total_memory_mib";
    includesEvaluation = false;
  };
  metrics = {
    peak_cache_server_total_memory_mib = {
      unit = "MiB";
      relevanceDescription = "A cache server without free memory stops during uploads and the CI builds that wait for it fail. This value shows how much memory the whole server uses at most during many large uploads, including the operating system and the database.";
    };
    peak_upload_client_memory_increase_mib = {
      unit = "MiB";
      relevanceDescription = "Uploads often run on the machine that builds packages. Memory for uploads isn't available for builds there.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "Every measurement has 3 rounds with new packages and takes the median. The cache software and its database restart before every round."
    "The benchmark reads the memory use every 0.05 seconds until all machines are idle again. The result of the server is the highest value. The result of the uploading machine is the highest value minus the value before the uploads. Shorter peaks can be missed."
    "The memory includes all processes and shared memory. It leaves out files that Linux keeps in memory and the memory of Linux itself, for example for network connections."
    "The client sends at most 1 Gbit/s, so all 16 upload commands run at the same time. A cache can still accept fewer uploads at once. A faster network can change the results."
    "Clients of niks3 and nix-s3-direct upload directly to the S3 storage, so their server receives no package. nix-s3-direct has no server software, so its result is the memory of an idle server. The memory of the S3 storage isn't part of the results."
    "harmonia has no upload. The client copies the packages with Nix over SSH into the Nix store of the server."
    "Some tools compress packages on the client, others on the server. Compare both results of a tool."
    "The packages contain random bytes. No tool can compress them or find equal parts in them."
    "Gradient keeps packages of up to 1 MiB in memory for faster downloads. The packages of this test are larger."
    "Every package has its own upload command. A single command for all packages can upload fewer packages at the same time and need less memory."
    "Gradient refuses uploads above 512 MiB by default. The benchmark raises this limit to 4 GiB with the setting `nar.maxUploadSize`."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The caches of PostgreSQL fill during the uploads and are part of the result. The Gradient developers chose the settings, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer."
  ];
}
