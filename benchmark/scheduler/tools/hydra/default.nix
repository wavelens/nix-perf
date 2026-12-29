# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  remoteCache = import ../../simulated_remote_cache.nix { inherit pkgs; };
  buildMachines = import ../../build_machines.nix { inherit pkgs lib; };

  chooseBuilderByLoadAndCores = { testUseCapacityScheduler, ... }: {
    services.hydra.queueRunner.settings = lib.mkIf testUseCapacityScheduler {
      machineFreeFn = "DynamicWithMaxJobLimit";
      machineSortFn = "CpuCoreCountWithSpeedFactor";
    };
  };

  pauseBuilderBySlotsOnly = { testUseCapacityScheduler, ... }: {
    # Every builder is above these limits, so it gets no builds in the mode Dynamic. The default mode Static ignores them.
    services.hydra-builder.settings = lib.mkIf (!testUseCapacityScheduler) {
      cpuPsiThreshold = -1.0;
      load1Threshold = -1.0;
    };
  };
in
{
  inherit (pkgs.hydra) version;
  actions = ./actions.py;

  machines = {
    client = remoteCache.clientConfiguration;

    server = { config, timeoutSeconds, ... }: {
      imports = [
        ../../../../nix/machines/postgres_vm_settings.nix
        chooseBuilderByLoadAndCores
        remoteCache.cacheTrustConfiguration
        buildMachines.noServerBuilds
        buildMachines.sshBuilds
      ];

      nix.settings.substituters = lib.mkForce (remoteCache.urls config.simulatedRemoteCacheCount);

      specialisation.server-builds-packages.configuration.services.hydra.evaluatorSettings.evaluator_max_jobs =
        lib.mkForce config.virtualisation.cores;

      services.hydra = {
        enable = true;
        useSubstitutes = true;
        hydraURL = "http://server:3000";
        notificationSender = "hydra@localhost";
        queueRunner = {
          grpc.address = "[::]";
          settings = {
            dispatchTriggerTimerInS = 1;
            maxUnsupportedTimeInS = timeoutSeconds;
          };
        };
        evaluatorSettings = {
          allow_import_from_derivation = true;
          evaluator_max_jobs = 0;
          eval_timeout = timeoutSeconds;
        };
      };

      systemd.services.hydra-admin-user = {
        wantedBy = [ "multi-user.target" ];
        requires = [ "hydra-init.service" ];
        after = [ "hydra-init.service" ];
        environment = {
          inherit (config.environment.variables) HYDRA_DATABASE_URL HYDRA_CONFIG HYDRA_DATA;
        };
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          User = "hydra";
        };
        script = "${config.services.hydra.package}/bin/hydra-create-user admin --role admin --password admin";
      };
    };

    builder = { maxBuildsPerBuilder, ... }: {
      imports = [
        buildMachines.sshBuilder
        pauseBuilderBySlotsOnly
      ];

      services.hydra-builder = {
        enable = true;
        queueRunnerAddr = "http://server:50051";
        settings = {
          maxJobs = maxBuildsPerBuilder;
          useSubstitutes = false;
        };
      };
    };
  };
}
