# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  inputs,
  storageConfiguration ? { },
}:
{
  version = "main ${inputs.gradient.shortRev}";
  actions = ./gradient_binary_cache.py;

  machines.server = {
    imports = [
      (import ../../nix/machines/gradient_ci_server.nix inputs)
      storageConfiguration
    ];
    environment.systemPackages = [
      inputs.gradient.packages.${pkgs.stdenv.hostPlatform.system}.gradient-cli
    ];
  };
}
