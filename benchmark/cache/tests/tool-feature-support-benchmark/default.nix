# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  allNixFeatures = ../../../../nix/machines/all_nix_features.nix;
  helloWithDebugSymbols = pkgs.hello.overrideAttrs { separateDebugInfo = true; };
in
{
  name = "Cache Feature Support Test";
  description = "Upload packages to a binary cache and use one feature after another, as a user of Nix would do.";
  steps = [
    ../../cache_benchmark_setup.py
    ../../package_cleanup_steps.py
    ./check_cache_features.py
  ];
  features = {
    build-logs = "Build logs (nix log)";
    content-addressed-packages = "Content-addressed packages";
    file-lists = "File list without a download (.ls)";
    debug-symbols = "Debug symbols by build ID";
    resumed-downloads = "Continue an interrupted download";
    protected-packages = "Protect a package from the cleanup";
  };
  featuresRelevanceDescription = "Without a feature, users need another service or have to download or build more.";
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 16 * 1024;
      configuration.imports = [ allNixFeatures ];
    };
    storage = {
      cpuCores = 2;
      memoryMiB = 4 * 1024;
      diskMiB = 16 * 1024;
      configuration = storage.garageSettings { storageVmDelayMs = 0; };
    };
    client = {
      cpuCores = 4;
      memoryMiB = 4 * 1024;
      diskMiB = 16 * 1024;
      configuration = {
        imports = [ allNixFeatures ];
        environment = {
          etc = {
            debug-symbols.source = helloWithDebugSymbols.debug;
            "text-package.nix".source = ./text_package.nix;
          };
          systemPackages = [
            pkgs.iptables
            pkgs.zstd
          ];
        };
      };
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  sizes = lib.genAttrs [ "small" "full" ] (_: {
    machineSets = 1;
    inputsPerMachineSet = 1;
    repetitions = 1;
  });
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 5;
  knownLimits = [
    "A check mark means that one small example worked. It doesn't mean that every use of the feature works. A yellow check mark means that the feature needs a setting that the other tests don't use."
    "Every package is built or created on the client and uploaded with the upload program of the tool. Gradient also has the logs and the content-addressed packages that its own workers build, but this test has no workers."
    "harmonia has no upload. The client copies packages and logs with Nix over SSH into the Nix store of the server."
    "nix-s3-direct uses the Nix options `write-nar-listing` and `index-debug-info`. Both are off by default."
    "File lists have to be at the address `<hash>.ls`, where Nix itself puts them. Gradient has the same lists at another address."
    "Debug symbols have to be at the address `debuginfo/<build ID>.debug`, where Nix itself puts them. The cache has 60 seconds to add them after the upload. The client then downloads them and compares them with the original."
    "For an interrupted download, the client closes all connections after a quarter of a package with 64 MiB. Nix can continue only if the cache sends the package without additional compression and can start in the middle of it."
    "For the cleanup, all clocks move 15 days ahead. The cache then deletes everything older than 14 days. harmonia uses the cleanup of Nix, which ignores the age. A protected package must stay and another one must be gone."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ."
  ];
}
