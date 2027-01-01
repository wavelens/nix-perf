# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  uploadedSmallPackageCount ? 32000,
  ...
}:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  emptyWebServer.services.nginx = {
    enable = true;
    virtualHosts.storage = {
      listen = [
        {
          addr = "0.0.0.0";
          port = 8404;
        }
      ];
      locations = {
        "/".return = 404;
        "= /nix-cache-info".return = ''200 "StoreDir: /nix/store\nWantMassQuery: 1\nPriority: 40\n"'';
      };
    };
  };
in
{
  name = "Missing Package Lookup Test";
  description = "Nix asks a binary cache for 10,000 packages that the cache does not have. Nix does this before every build of new packages. The cache contains ${toString uploadedSmallPackageCount} other packages of 3 KB.";
  resultVersion = 2;
  steps = [
    ../../cache_benchmark_setup.py
    ./missing_package_lookup_steps.py
  ];
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 32 * 1024;
      diskMiB = 32 * 1024;
      configuration.environment = {
        etc.uploaded-small-package-count.text = toString uploadedSmallPackageCount;
        systemPackages = [ pkgs.openssl ];
      };
    };
    storage = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
      configuration.imports = [
        emptyWebServer
        (storage.garageSettings { storageVmDelayMs = 0; })
      ];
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
    id = "downloading-packages";
    metric = "ms_per_missing_package";
    includesEvaluation = false;
  };
  metrics =
    lib.mapAttrs
      (_: relevanceDescription: {
        inherit relevanceDescription;
        unit = "ms/package";
      })
      {
        ms_per_missing_package = "Nix asks the cache for every new package before it builds it. This time delays every build with new packages.";
        ms_per_missing_package_empty_web_server = "No cache can be faster than this. Only the time above this value depends on the tool.";
      };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "The test measures only the answers for missing packages. It downloads and builds nothing."
    "Nix sends the requests with `nix-store --realise --dry-run`. It uses only 1 connection, so the result is the time the cache needs for one answer. Nix uses 25 connections by default. With 25 connections Nix itself was the limit and all tested tools were almost equal."
    "The result for nginx is the same lookup with an nginx web server without packages. It shows how much of the time for the cache comes from Nix and the virtual network. It should be the same for every tool."
    "The requests use HTTP without encryption, so the connection handles one request at a time. Caches on the internet usually use HTTPS with HTTP/2 and get many requests at once over one connection."
    "Public caches can have millions of packages. Lookups in a larger database or storage can take longer."
    "Clients of niks3 and nix-s3-direct ask the S3 storage. The other tools answer on the server."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient keeps up to 16 GiB of recently requested packages in the memory of its server. The Gradient developers chose this size for the benchmark. The default is 512 MiB."
    "Gradient limits the requests of each client address by default. The benchmark raises this limit to 1,000,000 requests per second."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
    "The lookup before the measurement uses other missing packages, so the cache can't answer from memory of an earlier lookup."
  ];
}
