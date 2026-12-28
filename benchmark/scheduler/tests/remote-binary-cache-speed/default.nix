# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  remoteCache = import ../../simulated_remote_cache.nix { inherit pkgs; };
  dependencyCountsByRepo = {
    many-dependencies = 2200;
    few-dependencies = 200;
  };
in
{
  name = "Remote Binary Cache Speed Test";
  description = "A commit needs one build with 2,200 small dependencies that a remote binary cache offers. The result is the additional time per dependency compared to a build with 200 dependencies.";
  steps = ./remote_cache_timing_steps.py;
  flake = lib-perf.writeManyRemoteCachePackagesFlakeRepo { inherit pkgs dependencyCountsByRepo; };
  repositoryNames = lib.attrNames dependencyCountsByRepo;
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 16 * 1024;
      diskMiB = 32 * 1024;
    };
    builder = {
      cpuCores = 2;
      memoryMiB = 4 * 1024;
      diskMiB = 32 * 1024;
    };
    client = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 16 * 1024;
      configuration = {
        environment.etc.remote-cache-signing-key.text = remoteCache.signingKey;
        nix.settings = {
          max-jobs = 4;
          extra-sandbox-paths = [ "/remote-cache-package-builds-allowed=${pkgs.emptyFile}" ];
        };
      };
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    additional_ms_per_remote_cache_dependency = {
      unit = "ms/dependency";
      relevanceDescription = "An update of nixpkgs replaces thousands of packages at once. The build of a commit can only start after all dependencies from cache.nixos.org have arrived.";
    };
    remote_cache_requests_per_dependency = {
      unit = "requests/dependency";
      relevanceDescription = "Every request to a remote cache waits for the network. Fewer requests make a CI system less dependent on the distance to the cache.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 25;
  knownLimits = [
    "The result includes the evaluation of the additional dependencies, the requests to the cache, the download, the saving in the Nix store and the way to the builder."
    "Every dependency is a text of a few bytes without own dependencies. The size of real packages adds download time and nested dependencies can add waiting time."
    "The cache answers a path after 20 to 80 milliseconds and 1% of the paths after 1 second. The delay of a path is the same for all tools."
    "Every measurement uses 5 commits per flake and takes the median. Every commit has new dependencies."
    "The machine that downloads and the number of concurrent requests differ per tool. All tools keep their default number of concurrent requests. The benchmark turns on `useSubstitutes` for the Hydra server. This option is off by default and Hydra can't download packages from a remote cache without it. The benchmark turns off `useSubstitutes` for the Hydra builder. This option is on by default. With it, a builder requests one dependency after another from the remote cache before it asks the server. grey-havens lets the builder download with `builders-use-substitutes`."
    "The number of requests includes all requests until the machines are idle again. Gradient also asks the cache for the build log of every downloaded package."
    "The benchmark asks Hydra and Gradient again and again whether the commit is finished. The pause between two requests is 0.1 seconds, or 1% of the elapsed time if that is more. This and the request itself make a measured time slightly too long."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The network between them has no other delay."
  ];
}
