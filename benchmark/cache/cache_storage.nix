# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  storageHost ? "storage",
}:
rec {
  bucket = "packages";
  region = "garage";
  endpoint = "${storageHost}:3900";

  # Fixed keys for the virtual machines of the benchmark. Never use them anywhere else.
  accessKeyId = "GK000102030405060708090a0b";
  secretAccessKey = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f";

  garageSettings =
    { storageVmDelayMs }:
    { config, ... }:
    {
      imports = [
        (import ../../nix/machines/network_delay_before_service.nix {
          serviceName = "garage";
          delayMs = storageVmDelayMs;
        })
      ];

      services.garage = {
        enable = true;
        package = pkgs.garage_2;
        settings = {
          replication_factor = 1;
          rpc_bind_addr = "[::]:3901";
          rpc_secret = secretAccessKey;
          s3_api = {
            s3_region = region;
            api_bind_addr = "[::]:3900";
          };
        };
      };

      systemd.services.garage-create-bucket-key = {
        wantedBy = [ "multi-user.target" ];
        after = [ "garage.service" ];
        path = [ config.system.path ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
        };
        script = ''
          until garage status; do sleep 0.5; done
          if garage bucket info ${bucket}; then exit; fi
          garage layout assign --zone main --capacity 10G "$(garage node id --quiet | cut -d@ -f1)"
          garage layout apply --version 1
          garage key import --yes -n benchmark ${accessKeyId} ${secretAccessKey}
          garage bucket create ${bucket}
          garage bucket allow --read --write --owner ${bucket} --key benchmark
        '';
      };
    };

  serviceAfterBucket = serviceName: {
    systemd.services.wait-for-storage-bucket = {
      requiredBy = [ "${serviceName}.service" ];
      before = [ "${serviceName}.service" ];
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.curl ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
        until curl --fail --silent --output /dev/null --aws-sigv4 aws:amz:${region}:s3 \
          --user ${accessKeyId}:${secretAccessKey} http://${endpoint}/${bucket}; do
          sleep 0.5
        done
      '';
    };
  };

  s3CacheAccess.environment = {
    etc.binary-cache-url.text = "s3://${bucket}?endpoint=http://${endpoint}&region=${region}";
    variables = {
      AWS_ACCESS_KEY_ID = accessKeyId;
      AWS_SECRET_ACCESS_KEY = secretAccessKey;
    };
  };
}
