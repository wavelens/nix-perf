# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  inputs,
  ...
}:
let
  inherit (pkgs.stdenv.hostPlatform) system;
  remoteCache = import ../../simulated_remote_cache.nix { inherit pkgs; };
  buildMachines = import ../../build_machines.nix { inherit pkgs lib; };
  storage = import ../../../cache/cache_storage.nix {
    inherit pkgs lib;
    storageHost = "server";
  };
  apiTokenFile = pkgs.writeText "niks3-api-token" "token-only-for-the-virtual-machines-of-the-benchmark";
  cacheAddress = "http://server:5751";
  schedulerAddress = "server:50052";

  sharedNixosConfig = { nodes, config, ... }: {
    imports = [
      inputs.nix-grpc-store.nixosModules.default
      remoteCache.cacheTrustConfiguration
    ];

    nix.settings.substituters = lib.mkForce (
      [ cacheAddress ] ++ remoteCache.urls config.simulatedRemoteCacheCount
    );

    systemd.services.nix-grpc-daemon.restartTriggers = [
      config.environment.etc."nix/nix.conf".source
    ];

    services.nix-grpc-daemon = {
      enable = true;
      # Without TLS, only this option allows the connection between the scheduler and the builders.
      trustClients = true;
      idleTimeout = null;
      minFree = "1G";
      niks3 = {
        package = inputs.niks3.packages.${system}.niks3;
        url = cacheAddress;
        cacheUrl = cacheAddress;
        tokenFile = "${apiTokenFile}";
        publicKeys = [ nodes.server.environment.etc."package-signing-keys/public".text ];
      };
    };
  };
in
{
  version = "main ${inputs.nix-grpc-store.shortRev}";
  actions = [
    ../../nix_build_service_steps.py
    ../../nix_build_commands.py
    ./actions.py
  ];

  machines = {
    client = remoteCache.clientConfiguration;

    server = { nodes, config, ... }: {
      imports = [
        sharedNixosConfig
        (storage.garageSettings { storageVmDelayMs = 0; })
        (import ../../../../nix/machines/niks3_cache_server.nix { inherit inputs storage apiTokenFile; })
        buildMachines.noServerBuilds
      ];

      environment = {
        systemPackages = [ pkgs.gitMinimal ];
        etc.nix-grpc-store-url.text =
          let
            builders = lib.filterAttrs (vmName: _: lib.hasPrefix "builder" vmName) nodes;
            buildSlots = lib.foldl' (slots: builder: slots + builder.nix.settings.max-jobs) 0 (
              lib.attrValues builders
            );
          in
          "grpc://server:50051?insecure=1&reschedule-retries=20&max-builds=${
            toString (lib.max 64 (2 * buildSlots))
          }";
      };

      programs.nix-grpc-store.enable = true;

      services = {
        niks3.readProxy.enable = true;
        nix-grpc-farm-lb = {
          enable = true;
          systems = [ system ];
          scheduler = schedulerAddress;
          maxStreams = 2048;
        };
        nix-grpc-daemon = {
          listen = "[::]:50052";
          advertise = schedulerAddress;
          roles = [ "scheduler" ];
          metricsListen = "127.0.0.1:9464";
        };
      };

      specialisation.server-builds-packages.configuration =
        let
          address = "${config.networking.primaryIPAddress}:50052";
        in
        {
          environment.etc.nix-grpc-builder-address.text = address;
          services.nix-grpc-daemon = {
            roles = lib.mkForce [
              "builder"
              "scheduler"
            ];
            advertise = lib.mkForce address;
          };
        };
    };

    builder =
      { config, maxBuildsPerBuilder, ... }:
      let
        address = "${config.networking.primaryIPAddress}:50051";
      in
      {
        imports = [ sharedNixosConfig ];

        environment.etc.nix-grpc-builder-address.text = address;
        nix.settings.max-jobs = maxBuildsPerBuilder;
        services.nix-grpc-daemon = {
          roles = [ "builder" ];
          scheduler = "http://${schedulerAddress}";
          advertise = address;
        };
      };
  };
}
