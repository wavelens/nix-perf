# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
{
  name = "Upload During Deletion Test";
  description = "One client uploads new packages of 3 KB to a binary cache, one after another. Meanwhile the cache deletes 10,000 old packages. The results are the time per upload with and without the deletion.";
  steps = [
    ../../cache_benchmark_setup.py
    ../../package_cleanup_steps.py
    ./upload_while_deleting_steps.py
  ];
  machines = import ../../deletion_test_machines.nix { inherit pkgs lib; };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "deleting-old-packages";
    metric = "ms_per_upload_while_deleting_packages";
    includesEvaluation = false;
  };
  metrics = {
    ms_per_upload_while_deleting_packages = {
      unit = "ms/upload";
      relevanceDescription = "Caches delete old packages regularly, often while CI uploads new ones. If this time is much longer than without a deletion, builds take longer during every cleanup.";
    };
    ms_per_upload_without_deletion = {
      unit = "ms/upload";
      relevanceDescription = "This is the normal time of an upload to the same cache. Compare the time during a deletion with it.";
    };
  };
  features.keeps-new-packages = "Keeps all packages that were uploaded during the deletion";
  featuresRelevanceDescription = "If a deletion also removes packages that were just uploaded, later builds can't download them and have to build them again.";
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 15;
  knownLimits = [
    "The cache holds 20,000 packages. 10,000 of them were uploaded 15 days before the others and the cache deletes everything older than 14 days."
    "Each upload is one command with one package that depends on nothing. The time includes the start of the upload program. A new package that depends on a package about to be deleted isn't part of the test."
    "The time without a deletion is the average of all uploads that start and end in the 30 seconds directly before the deletion. The other time is the average of all uploads that run at least partly during the deletion. Caches that delete faster have fewer such uploads."
    "The result doesn't show how long the deletion takes. The Unused Package Deletion Test measures that."
    "harmonia serves the Nix store of the server. Nix has no rule for the age of packages, so the benchmark creates garbage collector roots for the packages uploaded before the deletion and then runs `nix-store --gc`. Packages uploaded during the deletion have no such root, so Nix may delete them."
    "niks3 marks unused packages and deletes their files at least 6 hours later by default. The benchmark uses the option `force`, which deletes them in the same run."
    "nix-s3-direct has no result, because Nix can't delete packages from an S3 cache."
    "Gradient, niks3 and attic share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the developers of niks3 or attic. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 and attic use the default PostgreSQL version of NixOS."
    "Gradient keeps up to 16 GiB of recently requested packages in the memory of its server. The Gradient developers chose this size for the benchmark. The default is 512 MiB."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
