# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }: {
  inherit (pkgs.hydra) version;
  actions = ./actions.py;

  machines = {
    server = { config, timeoutSeconds, ... }: {
      imports = [ ../../../../nix/machines/postgres_vm_settings.nix ];

      services.hydra = {
        enable = true;
        hydraURL = "http://server:3000";
        notificationSender = "hydra@localhost";
        queueRunner = {
          grpc.address = "[::]";
          settings = {
            dispatchTriggerTimerInS = 1;
            maxUnsupportedTimeInS = timeoutSeconds;
          };
        };
        evaluatorSettings.eval_timeout = timeoutSeconds;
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

    builder = { config, ... }: {
      services.hydra-builder = {
        enable = true;
        queueRunnerAddr = "http://server:50051";
        settings.maxJobs = config.virtualisation.cores;
      };
      systemd.services.hydra-builder.wantedBy = lib.mkForce [ ];
    };
  };
}
