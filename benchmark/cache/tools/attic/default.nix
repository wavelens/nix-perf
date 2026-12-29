# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
let
  toml = pkgs.formats.toml { };
  storage = import ../../cache_storage.nix { inherit pkgs lib; };

  atticTokenSigningKeyEnvFile = pkgs.runCommand "attic-token-signing-key" { } ''
    echo ATTIC_SERVER_TOKEN_RS256_SECRET_BASE64="$(${lib.getExe pkgs.openssl} genrsa -traditional 4096 | base64 -w0)" > $out
  '';

  chunking = {
    nar-size-threshold = 65536;
    min-size = 16384;
    avg-size = 65536;
    max-size = 262144;
  };

  atticadmTokenCreationServerConfig = toml.generate "attic-token-creation.toml" {
    database.url = "sqlite://:memory:";
    storage = {
      type = "local";
      path = "/tmp";
    };
    inherit chunking;
  };

  atticClientConfig = pkgs.runCommand "attic-client.toml" { } ''
    set -a
    source ${atticTokenSigningKeyEnvFile}
    token=$(${pkgs.attic-server}/bin/atticadm --config ${atticadmTokenCreationServerConfig} make-token \
      --sub benchmark --validity 10y --create-cache main --configure-cache main --configure-cache-retention main --pull main --push main)
    printf 'default-server = "server"\n[servers.server]\nendpoint = "http://server:8080"\ntoken = "%s"\n' "$token" > $out
  '';

  cacheUploadMachine = {
    environment.systemPackages = [ pkgs.attic-client ];
    systemd.tmpfiles.rules = [ "L /root/.config/attic/config.toml - - - - ${atticClientConfig}" ];
  };
in
{
  inherit (pkgs.attic-server) version;
  actions = ./actions.py;

  machines = {
    server = { config, ... }: {
      imports = [
        ../../../../nix/machines/postgres_vm_settings.nix
        (storage.serviceAfterBucket "atticd")
        cacheUploadMachine
      ];

      services.postgresql = {
        enable = true;
        ensureDatabases = [ "atticd" ];
        ensureUsers = [
          {
            name = "atticd";
            ensureDBOwnership = true;
          }
        ];
      };

      systemd.services.atticd.serviceConfig.LimitNOFILE = 65536;
      systemd.services.delete-unused-packages.serviceConfig = {
        inherit (config.systemd.services.atticd.serviceConfig)
          DynamicUser
          EnvironmentFile
          Group
          User
          ;
        Type = "oneshot";
        ExecStart =
          lib.replaceStrings [ "--mode monolithic" ] [ "--mode garbage-collector-once" ]
            config.systemd.services.atticd.serviceConfig.ExecStart;
      };

      specialisation.resumed-downloads.configuration = {
        environment.etc.feature-setting.text = "`nar-size-threshold = 0`, which stops attic from sharing equal parts between packages";
        services.atticd.settings.chunking = chunking // {
          nar-size-threshold = 0;
        };
      };

      services.atticd = {
        enable = true;
        environmentFile = atticTokenSigningKeyEnvFile;
        settings = {
          database.url = "postgresql:///atticd?host=/run/postgresql&user=atticd";
          storage = {
            type = "s3";
            inherit (storage) bucket region;
            endpoint = "http://${storage.endpoint}";
            credentials = {
              access_key_id = storage.accessKeyId;
              secret_access_key = storage.secretAccessKey;
            };
          };
        };
      };
    };

    client = cacheUploadMachine;
  };
}
