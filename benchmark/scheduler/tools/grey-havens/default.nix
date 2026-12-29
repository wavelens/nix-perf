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
  nsh = inputs.nix-scheduler-hook.packages.${system}.nix-scheduler-hook;
  # The Nix fork that the plugin is built against. Every machine runs it, so
  # the server's plugin and the builders' daemons speak the same protocol.
  nix = inputs.nix-scheduler-hook.inputs.determinate.inputs.nix.packages.${system}.nix-cli;
  remoteCache = import ../../simulated_remote_cache.nix { inherit pkgs; };
  buildMachines = import ../../build_machines.nix { inherit pkgs lib; };
  mungeKey = "nix-perf-munge-key-only-for-benchmark-machines-0000";
  jwtKey = "nix-perf-jwt-key-only-for-benchmark-machines-0000";
  databasePassword = "nix-perf-database-password-only-for-benchmark-machines";

  selectBuilders = lib.filterAttrs (vmName: _: lib.hasPrefix "builder" vmName);

  featuresOfSomeBuilders =
    nodes:
    let
      features = lib.mapAttrsToList (_: builder: builder.nix.settings.system-features) (
        selectBuilders nodes
      );
    in
    lib.subtractLists (lib.foldl' lib.intersectLists (lib.head features) features) (
      lib.unique (lib.concatLists features)
    );

  # Slurm expects the same slurm.conf on every machine: the controller, the
  # node list and the partition come from the test's builders.
  slurmConfiguration =
    { nodes, ... }:
    let
      builders = selectBuilders nodes;
    in
    {
      services.slurm = {
        clusterName = "benchmark";
        controlMachine = "server";
        nodeName = lib.mapAttrsToList (
          vmName: builder:
          let
            slurmFeatures = lib.intersectLists (featuresOfSomeBuilders nodes) builder.nix.settings.system-features;
          in
          "${vmName} CPUs=${toString builder.virtualisation.cores} "
          + lib.optionalString (slurmFeatures != [ ]) "Features=${lib.concatStringsSep "," slurmFeatures} "
          + "State=UNKNOWN"
        ) builders;
        partitionName = [
          "benchmark Nodes=${lib.concatStringsSep "," (lib.attrNames builders)} Default=YES MaxTime=INFINITE Exclusive=NODE State=UP"
        ];
        # The REST API authenticates with JWT. The plugin reads the state of
        # its jobs from the accounting daemon, which runs on the server. The
        # scheduler looks at the queue every second, like the Hydra queue
        # runner in this benchmark.
        extraConfig = ''
          AuthAltTypes=auth/jwt
          AccountingStorageType=accounting_storage/slurmdbd
          AccountingStorageHost=server
          SchedulerParameters=sched_interval=1,bf_interval=1
          ReturnToService=2
        '';
      };
      systemd.tmpfiles.rules = [ "f /etc/munge/munge.key 0400 munge munge - ${mungeKey}" ];
      nix.package = nix;
    };
in
{
  version = "nsh ${inputs.nix-scheduler-hook.shortRev or "dirty"} on Nix ${nix.version}";
  actions = [
    ../../nix_build_service_steps.py
    ./actions.py
  ];

  machines = {
    client = remoteCache.clientConfiguration;

    server =
      {
        nodes,
        maxBuildsPerBuilder,
        testUseCapacityScheduler,
        ...
      }:
      {
        imports = [
          slurmConfiguration
          remoteCache.cacheTrustConfiguration
          buildMachines.noServerBuilds
          buildMachines.ciRootSshToBuilders
        ];

        services.slurm = {
          server.enable = true;
          rest.enable = true;
          enableStools = true;
          dbdserver = {
            enable = true;
            storagePassFile = "${pkgs.writeText "nix-perf-database-password" databasePassword}";
            # The REST daemon passes the JWT of the plugin on to the accounting daemon.
            extraConfig = ''
              AuthAltTypes=auth/jwt
              AuthAltParameters=jwt_key=/var/spool/slurmctld/jwt_hs256.key
            '';
          };
        };
        systemd.tmpfiles.rules = [ "f /var/spool/slurmctld/jwt_hs256.key 0400 slurm slurm - ${jwtKey}" ];
        # The controller registers the cluster with the accounting daemon when it starts.
        systemd.services.slurmctld = {
          after = [ "slurmdbd.service" ];
          wants = [ "slurmdbd.service" ];
        };

        services.mysql = {
          enable = true;
          package = pkgs.mariadb;
          initialScript = pkgs.writeText "nix-perf-database-init.sql" ''
            CREATE USER 'slurm'@'localhost' IDENTIFIED BY '${databasePassword}';
            GRANT ALL PRIVILEGES ON slurm_acct_db.* TO 'slurm'@'localhost';
          '';
          ensureDatabases = [ "slurm_acct_db" ];
          ensureUsers = [
            {
              name = "slurm";
              ensurePermissions."slurm_acct_db.*" = "ALL PRIVILEGES";
            }
          ];
        };

        environment = {
          systemPackages = [ pkgs.gitMinimal ];
          etc."nix/nsh-settings.conf".text = ''
            job-scheduler = slurm
            slurm-state-dir = /root/nsh
            systems = ${system}
            remote-building = true
            node-max-jobs = ${
              # The value 0 stands for the number of CPU cores of the reserved builder.
              toString (
                if testUseCapacityScheduler then
                  0
                else
                  lib.max maxBuildsPerBuilder (lib.head (lib.attrValues (selectBuilders nodes))).virtualisation.cores
              )
            }
            system-features = nsh ${toString (featuresOfSomeBuilders nodes)}
            slurm-feature-params = ${
              builtins.toJSON (
                lib.genAttrs (featuresOfSomeBuilders nodes) (constraints: {
                  inherit constraints;
                })
              )
            }
            ssh-user = root
          '';
        };

        # The plugin lets the builder ask the remote caches, not the server.
        nix.settings = {
          plugin-files = "${nsh}/lib/nsh.so";
          builders-use-substitutes = true;
        };
      };

    builder = { config, ... }: {
      imports = [
        slurmConfiguration
        remoteCache.cacheTrustConfiguration
        buildMachines.sshBuilder
      ];

      services.slurm.client.enable = true;
      systemd.services.slurmd.after = [
        "munged.service"
        "network-addresses-eth1.service"
      ];
      systemd.services.slurmd.postStop = ''
        timeout 60 scontrol update NodeName="$(</proc/sys/kernel/hostname)" State=DOWN Reason="shut down" || true
      '';
      nix.settings.substituters = lib.mkForce (remoteCache.urls config.simulatedRemoteCacheCount);
    };
  };
}
