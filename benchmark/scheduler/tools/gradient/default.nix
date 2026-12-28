# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  inputs,
  ...
}:
let
  emptyCache = import ../../empty_cache.nix { inherit pkgs; };
  buildMachines = import ../../build_machines.nix { inherit pkgs lib; };
in
{
  version = "main ${inputs.gradient.shortRev}";
  actions = [
    ../../../../nix/machines/admin_api_client.py
    ./actions.py
  ];

  machines = {
    client = emptyCache.clientConfiguration;

    server = { testUseCapacityScheduler, ... }: {
      imports = [
        (import ../../../../nix/machines/gradient_ci_worker.nix inputs)
        (import ../../../../nix/machines/gradient_ci_server_benchmark.nix inputs)
        emptyCache.serverConfiguration
        buildMachines.noServerBuilds
      ];

      specialisation.server-builds-packages.configuration.services.gradient.worker.capabilities.build =
        lib.mkForce true;

      services.gradient = {
        # The default policy also limits builds to the free CPU cores of a builder.
        scheduler.scoringPolicy = if testUseCapacityScheduler then "resource-aware" else "round-robin";
        state.caches.main.upstream_caches = [
          {
            type = "external";
            display_name = "empty";
            inherit (emptyCache) url;
            public_key = emptyCache.publicKey;
          }
        ];
        worker.capabilities = {
          eval = true;
          build = false;
        };
      };
    };

    builder = { maxBuildsPerBuilder, ... }: {
      imports = [ (import ../../../../nix/machines/gradient_ci_worker.nix inputs) ];

      nix.settings.max-jobs = lib.mkForce maxBuildsPerBuilder;

      services.gradient.worker = {
        capabilities = {
          eval = false;
          build = true;
        };
        # Connections stay open and need 11 MiB each, so the default of 304 can use up the memory of a builder.
        nixDaemon.maxConnections = buildMachines.maxConnections;
        build = {
          maxConcurrent = maxBuildsPerBuilder;
          metrics = true;
        };
      };
    };
  };
}
