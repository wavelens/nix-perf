# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  machines = import ../../same_package_test_machines.nix { inherit pkgs lib; };
in
{
  name = "Same Package Download Test";
  description = "8 machines download the same package with a single file of 512 MiB from a binary cache at the same moment, with `nix-store --realise`. In other rounds, one machine downloads it alone. If both times are equal, the other downloads don't slow it down.";
  steps = [
    ../../cache_benchmark_setup.py
    ./same_package_download_steps.py
  ];
  machines = lib.recursiveUpdate machines {
    server.configuration.environment = {
      etc = import ../../large_test_package_links.nix { inherit pkgs lib; };
      systemPackages = [ pkgs.openssl ];
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "many-clients";
    metric = "download_seconds_8_clients";
    includesEvaluation = false;
  };
  metrics = {
    download_seconds_8_clients.relevanceDescription = "All builders need a new compiler or another large package at the same moment, right after an update. They can't start their builds before the download ends.";
    download_seconds_1_client.relevanceDescription = "The same download without other machines. The difference to the time with 8 machines is the time that they lose by waiting for the same server or S3 storage.";
    server_and_storage_cpu_seconds_8_clients.relevanceDescription = "The CPU time that the server and the S3 storage need to send the package to 8 machines. A cache that repeats work for every download needs a larger server for the same number of builders.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "Every measurement has 5 rounds with one machine and 5 rounds with 8 machines, in turns. The time ends when the last machine has the package. The results are the medians."
    "Before each round, the cache software, its database and the S3 storage restart and the file caches inside the server and the storage are emptied. The first download reads from disk, the other 7 can use the data that it left in memory."
    "The computer that runs the virtual machines can keep their disks in its memory. Reads from disk are then faster than on a real server, for every tool."
    "The machines download into an empty Nix store in memory, so their disks don't matter. The time includes the decompression on these machines. A single download can be limited by the machine that downloads and not by the cache."
    "Clients of niks3 and nix-s3-direct read directly from the S3 storage. attic and Gradient send the package through their own server. harmonia sends it from the Nix store of its server."
    "Gradient keeps packages of up to 1 MiB in memory for faster downloads. The package of this test is larger."
    "The server has 8 CPU cores and the S3 storage has 4. The S3 storage is Garage on one machine. A provider like AWS S3 can send data to many machines at once without slowing down."
    "The file consists of files from Firefox, GIMP and other programs in a random order, so it compresses like real programs. All tools send it with zstd compression, each with its own default level. For nix-s3-direct, the benchmark selects zstd, because the default of Nix is the slower xz."
    "harmonia compresses the package again for each download. The other tools compress it once, during the upload."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. A real network with 1 or 10 Gbit/s limits all tools, most of all when 8 machines share the connection of one server."
  ];
}
