# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Already Cached Package Upload Test";
  description = "Upload 10,000 packages of 3 KB to a binary cache that already has all of them. CI jobs do this after almost every build.";
  steps = [
    ../../cache_benchmark_setup.py
    ./already_cached_upload_steps.py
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
      configuration.environment.systemPackages = [ pkgs.openssl ];
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "uploading-known-packages";
    metric = "ms_per_cached_package";
    includesEvaluation = false;
  };
  metrics = {
    ms_per_cached_package = {
      unit = "ms/package";
      relevanceDescription = "Most packages in a CI job are already in the cache. Every job pays this time anyway, even with nothing to upload.";
    };
    ms_per_cached_package_with_20_ms_network_delay = {
      unit = "ms/package";
      relevanceDescription = "CI machines and caches are often in different data centers. Tools that wait for many answers lose the most time there.";
    };
    ms_per_upload_command_with_one_cached_package = {
      unit = "ms/command";
      relevanceDescription = "Many CI systems start an upload after every single build. This is the time that each of these uploads takes even without new data.";
    };
    sent_bytes_per_cached_package = {
      unit = "B/package";
      relevanceDescription = "Data about packages that the cache already has brings no benefit. It only slows the upload down on slow connections.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "The test measures only how long the upload program needs to find out that the cache already has the packages. The first upload of the packages is not part of the results."
    "Upload commands receive 1,000 packages each. The commands run in sequence. They start with the default settings of the tool. They have no saved data from earlier uploads. The tools differ in the number of concurrent requests they send."
    "The time per package, with and without network delay, covers 10,000 packages uploaded 10 times. The time per upload command is an average over 100 commands. A single upload can finish in under a second, which is too short for accurate timing."
    "The result with network delay is the same upload with 20 ms from the client to all other machines. It shows how many times a tool waits for an answer."
    "The time per upload command is for one command with one package. It shows the time for the start of the program and the connection. harmonia also logs in over SSH every time. The other tools use an access token or key from before the measurement."
    "The sent bytes are the data that the client sent per package, as an average over the 10 uploads without network delay. The cache already had all packages. It includes the requests and most network headers. A package is about 2,300 bytes after compression, so any larger result means that the tool sent the packages again."
    "The packages have no dependencies. Tools that check all dependencies of a package need more time for real packages."
    "harmonia has no upload. The client copies packages with Nix over SSH into the Nix store of the server."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient keeps up to 16 GiB of recently requested packages in the memory of its server. The Gradient developers chose this size for the benchmark. The default is 512 MiB."
    "Gradient limits the requests of each client address by default. The benchmark raises this limit to 1,000,000 requests per second."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
