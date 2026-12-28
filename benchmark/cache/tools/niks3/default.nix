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
  cacheUploadMachine.environment = {
    systemPackages = [ packages.niks3 ];
    variables = {
      NIKS3_SERVER_URL = "http://server:5751";
      NIKS3_AUTH_TOKEN_FILE = apiTokenFile;
    };
  };
in
{
  version = "${packages.niks3.version} ${inputs.niks3.shortRev}";
  actions = ./actions.py;

  machines = {
    server.imports = [
      (import ../../../../nix/machines/niks3_cache_server.nix { inherit inputs storage apiTokenFile; })
      cacheUploadMachine
    ];

    client.imports = [
      storage.s3CacheAccess
      cacheUploadMachine
    ];
  };
}
