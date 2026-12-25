# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  inputs,
  ...
}:
let
  packages = inputs.niks3.packages.${pkgs.stdenv.hostPlatform.system};
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
  apiTokenFile = pkgs.writeText "niks3-api-token" "token-only-for-the-virtual-machines-of-the-benchmark";
in
{
  version = "${packages.niks3.version} ${inputs.niks3.shortRev}";
  actions = ./actions.py;

  machines = {
    server = {
      imports = [
        inputs.niks3.nixosModules.niks3
        ../../test_signing_key.nix
        ../../../../nix/machines/postgres_vm_settings.nix
        (storage.serviceAfterBucket "niks3")
      ];

      services.niks3 = {
        enable = true;
        package = packages.niks3;
        serverPackage = packages.niks3-server;
        httpAddr = "0.0.0.0:5751";
        database.createLocally = true;
        signKeyFiles = [ "/etc/package-signing-keys/secret" ];
        inherit apiTokenFile;
        s3 = {
          inherit (storage) bucket region endpoint;
          useSSL = false;
          accessKeyFile = pkgs.writeText "s3-access-key-id" storage.accessKeyId;
          secretKeyFile = pkgs.writeText "s3-secret-access-key" storage.secretAccessKey;
        };
      };

      environment = {
        systemPackages = [ packages.niks3 ];
        variables = {
          NIKS3_SERVER_URL = "http://server:5751";
          NIKS3_AUTH_TOKEN_FILE = apiTokenFile;
        };
      };
    };

    client = storage.s3CacheAccess;
  };
}
