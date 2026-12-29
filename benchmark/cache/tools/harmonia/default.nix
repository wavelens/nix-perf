# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, ... }:
let
  keys = import "${pkgs.path}/nixos/tests/ssh-keys.nix" pkgs;
  cacheUploadMachine = {
    environment.etc.server-ssh-key = {
      source = keys.snakeOilEd25519PrivateKey;
      mode = "0400";
    };
    programs.ssh.extraConfig = "Host server\n  IdentityFile /etc/server-ssh-key\n  StrictHostKeyChecking no\n";
  };
in
{
  inherit (pkgs.harmonia) version;
  actions = ./actions.py;

  machines.client = cacheUploadMachine;
  machines.server = {
    imports = [
      ../../test_signing_key.nix
      cacheUploadMachine
    ];
    services.openssh = {
      enable = true;
      settings.MaxStartups = 1000;
    };
    specialisation.resumed-downloads.configuration = {
      environment.etc.feature-setting.text = "`enable_compression = false`, which sends every package uncompressed";
      services.harmonia.cache.settings.enable_compression = false;
    };
    users.users.root.openssh.authorizedKeys.keys = [ keys.snakeOilEd25519PublicKey ];
    services.harmonia.cache = {
      enable = true;
      signKeyPaths = [ "/etc/package-signing-keys/secret" ];
    };
  };
}
