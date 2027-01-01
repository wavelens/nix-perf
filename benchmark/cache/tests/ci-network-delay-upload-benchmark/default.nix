# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
{
  name = "Upload With Network Delay Test";
  description = "Upload new packages of 3 KB to a binary cache with a network delay of 20 ms and 80 ms. The results show how often an upload waits for an answer from the network.";
  steps = [
    ../../cache_benchmark_setup.py
    ../../network_delay_steps.py
    ./network_delay_upload_steps.py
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
    metric = "ms_per_new_package_with_20_ms_network_delay";
    includesEvaluation = false;
  };
  metrics = {
    round_trips_per_upload_command_with_1000_new_packages = {
      unit = "round trips/command";
      relevanceDescription = "Round trips cost the full network latency. Uploads with many round trips get slow with a distant cache, even on a fast connection.";
    };
    round_trips_per_upload_command_with_one_new_package = {
      unit = "round trips/command";
      relevanceDescription = "CI systems that upload after every single build wait for these round trips each time.";
    };
    ms_per_new_package_with_20_ms_network_delay = {
      unit = "ms/package";
      relevanceDescription = "Shows how long new builds need to reach a cache in another data center. Other machines have to wait for them that long.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "The number of round trips is the additional time with 80 ms instead of 20 ms of delay, divided by 60 ms. This removes time that does not depend on the network, such as compression."
    "Every measurement repeats the uploads 5 times with each delay. The number of round trips uses the fastest upload for each delay, because other work on the computer can only make an upload slower. The time per package is the median."
    "The time per package comes from the upload commands with 1,000 packages. Tools send several requests at the same time by default, so a command can need fewer round trips than it has packages."
    "The number of round trips includes the start of the connection. harmonia also logs in over SSH every time. The other tools use an access token or key from before the measurement."
    "The test uses only two delays, so it cannot show whether the time grows evenly with the delay. A tool that is busy with other work during a delay of 20 ms gets a lower number of round trips."
    "The delay applies to all data that the client sends to the server and to the S3 storage. The network between the server and the storage has no additional delay. No data gets lost and the bandwidth is not limited."
    "New connections send only a few kilobytes at once and send more after every answer. This start of the connection also adds round trips, mostly for tools that send all packages over one connection, such as harmonia."
    "Every upload command starts without saved data from earlier commands, like on a new CI machine."
    "The connections use no TLS. HTTPS needs more round trips for every new connection."
    "The packages have no dependencies. Tools that check all dependencies of a package need more time for real packages."
    "harmonia has no upload. The client copies packages with Nix over SSH into the Nix store of the server."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient keeps up to 16 GiB of recently requested packages in the memory of its server. The Gradient developers chose this size for the benchmark. The default is 512 MiB."
    "Gradient limits the requests of each client address by default. The benchmark raises this limit to 1,000,000 requests per second."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
