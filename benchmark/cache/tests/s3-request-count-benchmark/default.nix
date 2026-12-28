# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  packageLinks = import ../../large_test_package_links.nix { inherit pkgs lib; };
in
{
  name = "S3 Request Count Test";
  description = "Upload a program with all its dependencies to a binary cache and download it again. The results show how many requests to the S3 storage each package needs.";
  steps = [
    ../../cache_benchmark_setup.py
    ./program_transfer_s3_counter_steps.py
  ];
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 32 * 1024;
      diskMiB = 32 * 1024;
      configuration =
        { options, ... }:
        {
          config = lib.optionalAttrs (options.services ? gradient.gc) {
            services.gradient.gc.deepIntervalSecs = 0;
          };
        };
    };
    storage = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
      configuration = {
        imports = [ (storage.garageSettings { storageVmDelayMs = 0; }) ];
        services.garage.settings.admin.api_bind_addr = "[::]:3903";
      };
    };
    client = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
      configuration.environment.etc = packageLinks;
    };
  };
  possibleInputs = map (lib.removePrefix "package-links/") (lib.attrNames packageLinks);
  metrics = {
    s3_put_post_list_requests_per_uploaded_package = {
      unit = "requests/package";
      relevanceDescription = "AWS charges about 12 times more for PUT, POST and LIST requests than for GET requests. Many small packages can cost more in requests than in storage.";
    };
    s3_non_delete_requests_per_uploaded_package = {
      unit = "requests/package";
      relevanceDescription = "Every request waits for an answer from the S3 storage. Uploads with many requests get slow with a distant storage and reach the request limit of the provider earlier.";
    };
    s3_non_delete_requests_per_downloaded_package = {
      unit = "requests/package";
      relevanceDescription = "Popular packages are downloaded many times. The requests of each download add up on the bill of the cache operator.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 5;
  knownLimits = [
    "The test counts requests, not time. Fewer requests don't always mean a faster cache."
    "The counts include all requests that reach the S3 storage, from the server and directly from the client. Deletions and cancelled uploads don't count because AWS doesn't charge for them."
    "attic splits packages of 64 KiB or more into parts and stores each part as a separate object. This needs more requests, but rebuilds use less storage. The storage test for rebuilds shows this advantage."
    "Tools split large packages into several upload requests, so the number of requests depends on the package sizes. Every measurement uses one of six programs with 1-2 GB of dependencies. The results of different programs can differ."
    "The cache and the S3 storage restart before the download, so no package is in the memory of the cache server."
    "Gradient keeps up to 16 GiB of recently requested packages in the memory of its server. The Gradient developers chose this size for the benchmark. The default is 512 MiB. Repeated downloads then need fewer requests than this test shows."
    "Background work of the server doesn't count. The test turns off the regular check of all stored packages in Gradient. With its default settings, Gradient sends at least 2,568 requests for each check and starts the next one about an hour after the last one ended."
    "Every tool compresses packages with its own default settings. nix-s3-direct uses zstd like Gradient and niks3, because the default of Nix is the slower xz."
    "The S3 storage is Garage on one machine. AWS S3 can report temporary errors and repeated requests raise the count. The test fails if Garage reports a server error."
    "A content delivery network in front of the cache can answer repeated downloads without any request to the S3 storage."
  ];
}
