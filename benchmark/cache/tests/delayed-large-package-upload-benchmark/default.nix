# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  packageMiB = 256;
  clientGbitPerSecond = 1;
in
{
  name = "Large Package Upload With Network Delay Test";
  description = "Upload one package of ${toString packageMiB} MiB to a binary cache over a network with ${toString clientGbitPerSecond} Gbit/s, with and without a network delay of 100 ms. A large difference means that the upload program waits for answers from the cache instead of using the bandwidth.";
  steps = [
    (builtins.toFile "package_and_network_size.py" ''
      PACKAGE_MIB = ${toString packageMiB}
      CLIENT_GBIT_PER_SECOND = ${toString clientGbitPerSecond}
    '')
    ../../cache_benchmark_setup.py
    ./delayed_upload_steps.py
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
    id = "uploading-new-packages";
    metric = "package_upload_100ms_delay_median_seconds";
    includesEvaluation = false;
  };
  metrics = {
    package_upload_100ms_delay_median_seconds.relevanceDescription = "CI machines often run in another part of the world than the cache. A single connection then waits for answers most of the time and uses only a part of the bandwidth. Other machines can't download the new package before its upload ends.";
    package_upload_no_delay_median_seconds.relevanceDescription = "The same upload to a cache close by. The difference to the time with delay is the time that the upload loses because of the distance.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "Every answer from the cache arrives 100 ms later. The delay applies to all data that the client sends to the server and to the S3 storage. The network between the server and the storage has no additional delay."
    "The client sends at most ${toString clientGbitPerSecond} Gbit/s with and without delay, so an upload needs at least 2.2 seconds."
    "No data gets lost. Real connections over long distances lose packets, which slows down single connections even more."
    "Every measurement has 5 uploads with delay and 5 without, in turns. Each one sends a new package. The results are the medians. One upload before the measurement isn't counted."
    "Each package is a single file with random data. It can't be compressed and has no repeated parts, so all tools have to send the same amount of data. The test checks how much data the client sends."
    "The time ends when the upload command ends. It includes the compression on the client and the work of the cache after the last data arrived. An upload without delay can therefore also be slower than the network."
    "The time also includes the start of new connections. They send only a few kilobytes at first and more after every answer."
    "All machines use the TCP settings that Linux and NixOS have by default. They limit how much data a connection sends before it needs an answer. Higher limits make uploads over a single connection faster."
    "Every tool uses its own upload program with the default number of connections. niks3 and nix-s3-direct send the package directly to the S3 storage. Gradient and attic send it to their own server."
    "harmonia has no upload. The client copies the package with Nix over SSH into the Nix store of the server. SSH has its own limit for data that it sends without an answer."
    "The connections use no TLS, except that harmonia uses SSH."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
    "All virtual machines run on the same computer."
  ];
}
