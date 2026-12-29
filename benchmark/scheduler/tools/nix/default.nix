# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  remoteCache = import ../../simulated_remote_cache.nix { inherit pkgs; };
  buildMachines = import ../../build_machines.nix { inherit pkgs lib; };
in
{
  inherit (pkgs.nix) version;
  actions = [
    ../../nix_build_service_steps.py
    ../../nix_build_commands.py
    ../../nix_build_server_steps.py
    ./actions.py
  ];

  machines = {
    client = remoteCache.clientConfiguration;

    server = { config, ... }: {
      imports = [
        remoteCache.cacheTrustConfiguration
        buildMachines.noServerBuilds
        buildMachines.sshBuilds
      ];

      environment.systemPackages = [ pkgs.gitMinimal ];
      nix.settings.substituters = lib.mkForce (remoteCache.urls config.simulatedRemoteCacheCount);
    };

    builder = buildMachines.sshBuilder;
  };
}
