# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
{
  name = "Unused Package Deletion Test";
  description = "Delete 10,000 packages of 3 KB that nobody used for 14 days from a binary cache with 60,100 packages. The results are the time per deleted package and the time of a run with only 100 packages to delete.";
  steps = [
    ../../cache_benchmark_setup.py
    ../../package_cleanup_steps.py
    ./unused_package_deletion_steps.py
  ];
  machines = import ../../deletion_test_machines.nix { inherit pkgs lib; };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "deleting-old-packages";
    metric = "ms_per_deleted_package";
    includesEvaluation = false;
  };
  metrics = {
    ms_per_deleted_package = {
      unit = "ms/package";
      relevanceDescription = "A cache grows with every build. If it deletes old packages slower than new ones arrive, its storage fills up.";
    };
    gc_delete_100_unused_from_50000_seconds = {
      unit = "s";
      relevanceDescription = "Regular cleanups delete only a few packages. This time shows how long the cache needs to find them among all packages that stay.";
    };
  };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "Packages belong to groups of 100. One package of each group depends directly or indirectly on the other 99, like a program on its libraries. Unused and used packages never share dependencies."
    "The clocks of all virtual machines move ahead by 5 days after each of the 3 uploads and between the 2 deletions. Every tool except harmonia then deletes the packages that are older than 14 days."
    "The time ends when the tool reports that its deletion has finished. After that, the benchmark checks that exactly the files of the unused packages are gone from the storage. Nobody uploads or downloads during the deletion."
    "The time per deleted package is the difference between deleting 10,000 and 100 packages, divided by 9,900. The time for deleting 100 packages shows mostly how long a tool searches through the 50,000 packages that stay. Larger caches can need more time per package."
    "harmonia serves the Nix store of the server. Nix has no rule for the age of packages, so the benchmark creates garbage collector roots for the used packages and then runs `nix-store --gc`."
    "niks3 marks unused packages and deletes their files at least 6 hours later by default. The benchmark uses the option `force`, which deletes them in the same run. The time of niks3 includes the cleanup of its database tables. Gradient and attic leave this cleanup to PostgreSQL."
    "attic deletes every old package, even if a newer package depends on it. Gradient, niks3 and harmonia check these dependencies first."
    "nix-s3-direct has no result, because Nix can't delete packages from an S3 cache."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient keeps up to 16 GiB of recently requested packages in the memory of its server. The Gradient developers chose this size for the benchmark. The default is 512 MiB."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
