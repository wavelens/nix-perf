# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  packageCount ? 500000,
  ...
}:
let
  clientCount = 16;
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  rate = unit: relevanceDescription: {
    inherit unit relevanceDescription;
    better = "higher";
  };
in
{
  name = "Tiny Package Upload and Download Test";
  description = "16 clients upload 500,000 random packages of 3 KB to a binary cache and request random packages from it. They first only upload, then only request packages, then do both at the same time.";
  steps = [
    ../../cache_benchmark_setup.py
    ../../small_package_steps.py
  ];
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 32 * 1024;
      diskMiB = 64 * 1024;
    };
    storage = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 64 * 1024;
      configuration = storage.garageSettings { storageVmDelayMs = 0; };
    };
    client = {
      machineCount = clientCount;
      cpuCores = 2;
      memoryMiB = 4 * 1024;
      diskMiB = 16 * 1024;
      configuration = {
        environment = {
          etc.packages-per-client.text = toString (packageCount / clientCount);
          systemPackages = [
            pkgs.oha
            pkgs.openssl
          ];
        };
      };
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "uploading-new-packages";
    metric = "uploads_per_second";
    includesEvaluation = false;
  };
  metrics = {
    uploads_per_second = rate "uploads/s" "Large CI systems finish many small builds at the same time. If the cache accepts them too slowly, other machines wait for these builds.";
    requests_per_second = rate "requests/s" "Decides how many machines can use the cache at the same time before their requests have to wait.";
    uploads_per_second_during_requests = rate "uploads/s" "A cache receives new packages while others request packages. A value far below the uploads alone means that users of the cache slow down CI jobs.";
    requests_per_second_during_uploads = rate "requests/s" "A cache answers requests while CI jobs upload packages. A value far below the requests alone means that uploads slow down all users of the cache.";
  };
  timeoutSeconds = 4 * 3600;
  expectedMeasurementMinutes = 60;
  sizes = lib.genAttrs [ "small" "full" ] (_: {
    machineSets = 3;
    inputsPerMachineSet = 1;
    repetitions = 1;
  });
  knownLimits = [
    "The packages are tiny, so the results show how many uploads and requests a cache can handle. They say nothing about the bandwidth for large packages."
    "Uploads use the default settings of each tool's upload program. Each client runs 8 of these programs at once, each with 25 packages. The tools differ in concurrent uploads, for example 4 packages at a time for each program of Gradient and 30 for niks3."
    "harmonia has no upload. Clients copy packages with Nix over SSH into the Nix store of the server."
    "Download requests come from the program oha, not from Nix. Nix also unpacks packages and writes them to disk, so 16 actual Nix clients would send fewer requests. Half of the requested URLs are narinfo files. The other half are package archives."
    "Each client keeps 64 connections open and requests only packages that it uploaded itself. The test reads all narinfo files once before measuring requests, so the cache can already have them in memory."
    "Clients read the packages of attic, niks3 and nix-s3-direct directly from the S3 storage, which has its own 4 CPU cores. The attic server first redirects each package request to the storage. The program oha opens a new connection for each redirect, but Nix reuses its connections. Gradient and harmonia answer all requests on the server."
    "Gradient limits the requests of each client address by default. The benchmark raises the limit for downloads, because 16 clients stand for many more users. The upload limit for each client address can't be changed: 10,000 requests at once, then 500 per second. Each package needs two requests, so the limit starts after about 5,000 packages per client. After that, all 16 clients together can upload at most 4,000 packages per second."
    "Each client uploads 200 packages before the measurement. A wait of 90 seconds follows, because PostgreSQL has no table statistics during the first minute and answers slowly until then."
    "The upload speed covers only the time in which all clients run 8 upload programs. Requests without uploads run for 60 seconds. Requests during uploads stop when the first client has finished its uploads."
    "Only successful requests count. The measurement fails if the cache rejects more than 1% of the requests or any upload."
    "The number of connections and upload programs is fixed. A cache could reach a higher maximum with other numbers."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient keeps up to 16 GiB of recently requested packages in the memory of its server. The Gradient developers chose this size for the benchmark. The default is 512 MiB. Only packages of up to 1 MiB stay in this memory. The server has 32 GiB of memory for every tool."
    "All virtual machines run on the same computer. The results don't include the limits of a real network."
  ];
}
