# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  keys = import "${pkgs.path}/nixos/tests/ssh-keys.nix" pkgs;
in
{
  inherit (pkgs.nix) version;
  actions = ./actions.py;

  machines = {
    server = { nodes, ... }: {
      environment = {
        systemPackages = [ pkgs.gitMinimal ];
        etc.builder-ssh-key = {
          source = keys.snakeOilEd25519PrivateKey;
          mode = "0400";
        };
      };

      programs.ssh.extraConfig = "Host builder*\n  StrictHostKeyChecking no\n";

      nix = {
        distributedBuilds = true;
        settings.max-jobs = 0;
        buildMachines = lib.mapAttrsToList (hostName: builder: {
          inherit hostName;
          protocol = "ssh-ng";
          sshUser = "root";
          sshKey = "/etc/builder-ssh-key";
          system = pkgs.stdenv.hostPlatform.system;
          maxJobs = builder.virtualisation.cores;
        }) (lib.filterAttrs (vmName: _: lib.hasPrefix "builder" vmName) nodes);
      };
    };

    builder = { config, ... }: {
      services.openssh.enable = true;
      users.users.root.openssh.authorizedKeys.keys = [ keys.snakeOilEd25519PublicKey ];
      nix.settings.max-jobs = config.virtualisation.cores;
    };
  };
}
