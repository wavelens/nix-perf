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
  dependencyCount = 50;
  timeoutMinutes = 20;
  secondsBetweenOutages = 65;
  machines = import ../../remote_cache_test_machines.nix { inherit pkgs; };
  addSecondCache =
    machine:
    machine
    // {
      configuration = {
        imports = [ ../../remote_cache_count_option.nix ];
        simulatedRemoteCacheCount = 2;
      };
    };
in
{
  name = "Unreachable Binary Cache Test";
  description = "A build needs ${toString dependencyCount} small dependencies from a remote binary cache. A second binary cache comes before it in the settings, but the network drops all packets to the second one, so it never answers. The result is the time until the package is built, compared to the same build while the second cache answers that it doesn't have the dependencies.";
  steps = [
    (builtins.toFile "unreachable_cache_constants.py" ''
      DEPENDENCY_COUNT = ${toString dependencyCount}
      TIMEOUT_SECONDS = ${toString timeoutMinutes} * 60
      SECONDS_BETWEEN_OUTAGES = ${toString secondsBetweenOutages}
    '')
    ../../build_sign_cache_steps.py
    ./unreachable_cache_steps.py
  ];
  flake = lib-perf.writeManyRemoteCachePackagesFlakeRepo {
    inherit pkgs;
    dependencyCountsByRepo.${repositoryName} = dependencyCount;
  };
  repositoryNames = [ repositoryName ];
  machines = machines // {
    server = addSecondCache machines.server;
    builder = addSecondCache machines.builder;
    client = machines.client // {
      configuration = {
        imports = [ machines.client.configuration ];
        environment.systemPackages = [ pkgs.iptables ];
      };
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    build_first_commit_offline_cache_seconds.relevanceDescription = "Private binary caches sometimes go offline, for example during maintenance or when a VPN is down. This is the first commit after that. If a tool waits for the cache again for every package, the commit takes much longer. If a tool needs an answer from every cache, the commit has to wait until the cache is back.";
    build_second_commit_offline_cache_seconds.relevanceDescription = "The next commit while the cache is still offline. A tool that remembers this doesn't have to wait for the cache again.";
    build_commit_both_caches_seconds.relevanceDescription = "The same build while both caches answer. The difference to the times with the offline cache is the time that a tool loses by waiting for it.";
  };
  timeoutSeconds = 3 * 3600;
  expectedMeasurementMinutes = 60;
  knownLimits = [
    "Every measurement has 3 rounds and takes the medians. A round builds two commits with both caches, of which only the second one counts. Then it builds two commits, one after another, while the second cache is offline. Every commit has new dependencies. The machines are idle before each commit. At least ${toString secondsBetweenOutages} seconds pass between two rounds, because Gradient doesn't ask a cache for 60 seconds after repeated errors."
    "The second cache disappears between two commits. It answered the commit before, so a tool can already have saved its settings, such as its priority. The benchmark restarts the web server of both caches just before that, so no tool has an open connection to the cache."
    "Preparing the second commit takes some seconds. A tool that forgets the offline cache faster than that has no advantage in the second commit."
    "A measurement fails if the build of a commit fails or takes longer than ${toString timeoutMinutes} minutes."
    "All tools keep their default timeouts and retries. With the defaults, Nix continues without the offline cache only because another cache comes after it. If the offline cache is the last one, a Nix build fails unless the setting `fallback` is on."
    "Both caches have the same priority. Gradient asks them at the same time, the other tools ask the offline cache first. The cache with the dependencies answers a path after 20 to 81 milliseconds and 1% of the paths after 1 second."
    "The time includes the evaluation, the download of the dependencies and one short build. These parts are the same in both cases."
    "The machine that asks the caches differs per tool. For grey-havens it is the builder. nix-grpc-store also has its own cache on the server, which always answers."
    "Gradient copies every dependency into its own binary cache before the build, which is its default. Gradient can turn this off for each cache."
    "The benchmark turns on `useSubstitutes` for the Hydra server. This option is off by default and Hydra can't download packages from a remote cache without it."
    "The benchmark asks Hydra and Gradient again and again whether the commit is finished. The pause between two requests is 0.1 seconds, or 1% of the elapsed time if that is more. This and the request itself make a measured time slightly too long."
    "Gradient and Hydra share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the Hydra developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. Hydra uses the default PostgreSQL version of NixOS."
    "All virtual machines run on the same computer. The network between them has no other delay."
  ];
}
