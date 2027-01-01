# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Download With Network Delay Test";
  description = "Download 500 packages from a binary cache with a network delay of 100 ms and 400 ms, once without dependencies between them and once in 50 levels of dependencies. The results show how often a download waits for an answer from the network.";
  steps = [
    ../../cache_benchmark_setup.py
    ../../network_delay_steps.py
    ./network_delay_download_steps.py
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
  topic = {
    id = "downloading-packages";
    metric = "round_trips_per_download_command_with_500_packages_in_50_levels";
    includesEvaluation = false;
  };
  metrics = {
    round_trips_per_download_command_with_500_packages_without_dependencies = {
      unit = "round trips/command";
      relevanceDescription = "Round trips cost the full network delay. Downloads with many round trips get slow with a distant cache, even on a fast connection.";
    };
    round_trips_per_download_command_with_500_packages_in_50_levels = {
      unit = "round trips/command";
      relevanceDescription = "Nix learns the dependencies of a package only from the answer of the cache, so it asks for one level of dependencies after another. Real programs often have many levels.";
    };
    new_tcp_connections_per_500_packages = {
      unit = "connections";
      relevanceDescription = "Every new connection waits for at least one more round trip and for more with HTTPS. Caches that close connections or redirect to another server need more of them.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = [
    "The number of round trips is the additional time with 400 ms instead of 100 ms of delay, divided by 300 ms. This removes time that does not depend on the network, such as compression."
    "Every measurement repeats each download 5 times with each delay. The results are medians. The number of connections counts only the packages without dependencies. The measurement fails if it finds fewer round trips than Nix needs for the levels of dependencies."
    "The test uses only two delays, so it cannot show whether the time grows evenly with the delay. The delays are longer than in most real networks, so that other work on the computer changes the result less."
    "The delay applies to all data that the client sends to the server and to the S3 storage. The network between the server and the storage has no additional delay. No data gets lost and the bandwidth is not limited."
    "Half of the packages have 8 KiB and half have 128 KiB, with random text that compresses to about 30% of its size. New connections send only a few kilobytes at once and send more after every answer, so larger packages need more round trips."
    "Every package is downloaded once before the measurement, so caches that keep packages in memory have them there. The client keeps its empty Nix store in memory, so its disk doesn't matter."
    "Every download starts without saved data from earlier downloads, like on a new CI machine. Nix uses its default settings with up to 25 connections and 16 downloads at the same time."
    "The connections use no TLS and no HTTP/2. HTTPS needs more round trips for every new connection. A web server with HTTP/2 in front of the cache can save some."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient keeps up to 16 GiB of recently requested packages in the memory of its server. The Gradient developers chose this size for the benchmark. The default is 512 MiB."
    "Gradient limits the requests of each client address by default. The benchmark raises this limit to 1,000,000 requests per second."
    "The attic server redirects downloads of packages below 64 KiB to the S3 storage, so its clients need more connections. It sends larger packages itself."
    "Every tool compresses packages with its own default settings. nix-s3-direct uses zstd like Gradient and niks3, because the default of Nix is the slower xz."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
