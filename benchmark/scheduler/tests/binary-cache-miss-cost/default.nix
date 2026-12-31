# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  repositoryName = "remote-dependencies";
  dependencyCount = 1000;
  cacheCount = 5;
  machines = import ../../remote_cache_test_machines.nix { inherit pkgs; };
  addMoreCaches =
    machine:
    machine
    // {
      configuration = {
        imports = [ ../../remote_cache_count_option.nix ];
        specialisation.four-additional-remote-binary-caches.configuration.simulatedRemoteCacheCount =
          cacheCount;
      };
    };
in
{
  name = "Binary Cache Miss Cost Test";
  description = "A build needs ${toString dependencyCount} small dependencies from a remote binary cache. The result is the time until it is built with only this cache and with ${toString (cacheCount - 1)} more caches that don't have the dependencies.";
  steps = [
    ../../build_sign_cache_steps.py
    ./cache_count_timing_steps.py
  ];
  flake = lib-perf.writeManyRemoteCachePackagesFlakeRepo {
    inherit pkgs;
    dependencyCountsByRepo.${repositoryName} = dependencyCount;
  };
  repositoryNames = [ repositoryName ];
  machines = machines // {
    server = addMoreCaches machines.server;
    builder = addMoreCaches machines.builder;
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "using-the-cache";
    metric = "five_caches_requests_per_dependency";
    includesEvaluation = false;
  };
  metrics = {
    five_caches_thousand_dependencies_seconds.relevanceDescription = "Many projects use their own binary caches in addition to cache.nixos.org. If a tool asks one cache after another, every cache without the package makes the build wait longer.";
    five_caches_requests_per_dependency = {
      unit = "requests";
      relevanceDescription = "The average number of requests to all caches for one dependency. ${toString cacheCount} means that the tool asks every cache once. 1 means that it only asks the cache that has the dependency. More than ${toString cacheCount} means that it asks some caches more than once.";
    };
    one_cache_thousand_dependencies_seconds.relevanceDescription = "The same build with only the cache that has the dependencies. The difference to the time with ${toString cacheCount} caches is the additional time that the other caches cause.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 30;
  knownLimits = [
    "All caches have the same priority. The one with the dependencies is the last in the list. Gradient asks up to 4 caches at the same time. If there are more, it asks one after another and starts with the cache that had the most hits before."
    "The time includes the evaluation, the download of the dependencies and one short build. These parts are the same with 1 and with ${toString cacheCount} caches. The Remote Binary Cache Speed Test measures the download."
    "Every dependency is a text of a few bytes without own dependencies."
    "Every cache answers a path after 20 to 81 milliseconds and 1% of the paths after 1 second. The delay depends on the cache and the path. It is the same for all tools."
    "Every measurement uses 3 commits for each number of caches, which alternate, and takes the median. Every commit has new dependencies. After a change of the number of caches, one more commit is built that doesn't count."
    "Gradient copies every dependency into its own binary cache before the build, which is its default. Gradient can turn this off for each cache."
    "The machine that asks the caches differs per tool. For grey-havens it is the builder. All tools keep their default number of concurrent requests. nix-grpc-store also has its own cache on the server and asks it for every dependency."
    "The benchmark turns on `useSubstitutes` for the Hydra server. This option is off by default and Hydra can't download packages from a remote cache without it."
    "The benchmark asks Hydra and Gradient again and again whether the commit is finished. The pause between two requests is 0.1 seconds, or 1% of the elapsed time if that is more. This and the request itself make a measured time slightly too long."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The network between them has no other delay."
  ];
}
