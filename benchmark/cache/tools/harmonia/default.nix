# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, ... }:
{
  inherit (pkgs.harmonia) version;
  actions = ./actions.py;

  machines.server = {
    imports = [ ../../test_signing_key.nix ];
    services.harmonia.cache = {
      enable = true;
      signKeyPaths = [ "/etc/package-signing-keys/secret" ];
    };
  };
}
