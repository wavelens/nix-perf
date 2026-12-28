# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib }:
let
  keys = import "${pkgs.path}/nixos/tests/ssh-keys.nix" pkgs;
  maxConnections = 64;
in
rec {
  inherit maxConnections;

  noServerBuilds = { config, ... }: {
    nix.settings.max-jobs = lib.mkForce 0;
    specialisation.server-builds-packages.configuration.nix = {
      buildMachines = lib.mkForce [ ];
      settings.max-jobs = lib.mkOverride 40 config.virtualisation.cores;
    };
  };

  ciRootSshToBuilders = {
    environment.etc.builder-ssh-key = {
      source = keys.snakeOilEd25519PrivateKey;
      mode = "0400";
    };

    programs.ssh.extraConfig = ''
      Host builder*
        User root
        IdentityFile /etc/builder-ssh-key
        StrictHostKeyChecking no
    '';
  };

  sshBuilds = { nodes, testUseCapacityScheduler, ... }: {
    imports = [ ciRootSshToBuilders ];

    nix = {
      distributedBuilds = true;
      buildMachines = lib.mapAttrsToList (hostName: builder: {
        inherit hostName;
        protocol = "ssh-ng";
        sshUser = "root";
        sshKey = "/etc/builder-ssh-key";
        system = pkgs.stdenv.hostPlatform.system;
        maxJobs = builder.nix.settings.max-jobs;
        speedFactor = if testUseCapacityScheduler then builder.virtualisation.cores else 1;
        supportedFeatures = builder.nix.settings.system-features;
      }) (lib.filterAttrs (vmName: _: lib.hasPrefix "builder" vmName) nodes);
    };
  };

  sshBuilder = { maxBuildsPerBuilder, ... }: {
    services.openssh = {
      enable = true;
      settings.MaxStartups = toString maxConnections;
    };
    users.users.root.openssh.authorizedKeys.keys = [ keys.snakeOilEd25519PublicKey ];
    nix.settings.max-jobs = maxBuildsPerBuilder;
  };
}
