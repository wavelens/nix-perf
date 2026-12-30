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
  tlsCertificatesAndKeys =
    pkgs.runCommand "tribuchet-tls-certificates-and-keys"
      { nativeBuildInputs = [ inputs.tribuchet.packages.${system}.default ]; }
      ''
        tribuchet ca init --dir $out/ca
        tribuchet ca issue server --dir $out/ca
        tribuchet ca issue builder --dir $out/ca
        mv $out/ca/server.crt $out/ca/hub.crt
        mv $out/ca/server.key $out/ca/hub.key
      '';
in
{
  version = "main ${inputs.tribuchet.shortRev}";
  actions = [
    ../../nix_build_service_steps.py
    ../../nix_build_commands.py
    ../../nix_build_server_steps.py
    ./actions.py
  ];

  machines = {
    client = remoteCache.clientConfiguration;

    server =
      { nodes, config, ... }:
      let
        builders = lib.filterAttrs (vmName: _: lib.hasPrefix "builder" vmName) nodes;
        maxJobsPerCommand =
          2 * lib.foldl' (jobs: builder: jobs + builder.nix.settings.max-jobs) 0 (lib.attrValues builders);
      in
      {
        imports = [
          inputs.tribuchet.nixosModules.default
          remoteCache.cacheTrustConfiguration
        ];

        environment.systemPackages = [ pkgs.gitMinimal ];

        nix.settings = {
          substituters = lib.mkForce (remoteCache.urls config.simulatedRemoteCacheCount);
          max-jobs = maxJobsPerCommand;
          cores = lib.foldl' (cores: builder: lib.max cores builder.virtualisation.cores) 1 (
            lib.attrValues builders
          );
          # The tests run up to 9 build commands at once. The builds run on builders, but the tests reserve 65536 user IDs for each build on the server.
          experimental-features = [ "auto-allocate-uids" ];
          auto-allocate-uids = true;
          id-count = 65536 * lib.max 512 (4 * maxJobsPerCommand);
        };

        services.tribuchet-hub = {
          enable = true;
          configDir = tlsCertificatesAndKeys;
          settings.metrics-listen = "127.0.0.1:7438";
          externalBuilders = {
            enable = true;
            nixPackage = pkgs.nixVersions.nix_2_35;
            # This patch lets the server build a package itself when no builder is connected.
            patchNix = false;
            recursiveNix = true;
          };
        };

        specialisation.server-builds-packages.configuration.nix.settings = {
          external-builders = lib.mkForce "[]";
          max-jobs = lib.mkForce config.virtualisation.cores;
        };
      };

    builder = { maxBuildsPerBuilder, ... }: {
      imports = [ inputs.tribuchet.nixosModules.default ];

      nix.settings.max-jobs = maxBuildsPerBuilder;
      services.tribuchet-worker = {
        enable = true;
        agents = maxBuildsPerBuilder;
        keyFile = "${tlsCertificatesAndKeys}/ca/builder.key";
        settings = {
          hub = "https://server:7437";
          ca-cert = "${tlsCertificatesAndKeys}/ca/ca.crt";
          cert = "${tlsCertificatesAndKeys}/ca/builder.crt";
          max-jobs = maxBuildsPerBuilder;
          recursive-nix = true;
        };
      };
    };
  };
}
