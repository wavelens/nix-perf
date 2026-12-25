# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  inputs,
  ...
}:
let
  storage = import ../../cache_storage.nix { inherit pkgs lib; };
in
import ../../gradient_cache.nix {
  inherit pkgs inputs;
  storageConfiguration = {
    imports = [ (storage.serviceAfterBucket "gradient-server") ];

    environment.etc.s3-secret-access-key.text = storage.secretAccessKey;
    services.gradient = {
      storage.backend = "s3";
      s3 = {
        inherit (storage) bucket region accessKeyId;
        endpoint = "http://${storage.endpoint}";
        secretAccessKeyFile = "/etc/s3-secret-access-key";
      };
    };
  };
}
