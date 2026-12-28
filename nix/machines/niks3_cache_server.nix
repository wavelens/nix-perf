# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  inputs,
  storage,
  apiTokenFile,
}:
{ pkgs, ... }:
let
  packages = inputs.niks3.packages.${pkgs.stdenv.hostPlatform.system};
in
{
  imports = [
    inputs.niks3.nixosModules.niks3
    ../../benchmark/cache/test_signing_key.nix
    ./postgres_vm_settings.nix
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
}
