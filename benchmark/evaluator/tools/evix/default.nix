# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, inputs, ... }:
{
  inherit (inputs.evix.packages.${pkgs.stdenv.hostPlatform.system}.default) version;
  actions = [
    ../../command_line_evaluator_actions.py
    ./actions.py
  ];
  machines.client = {
    imports = [ inputs.evix.nixosModules.default ];

    users.users.evaluator.linger = true;
    # The daemon can write only to folders that exist at startup.
    systemd.tmpfiles.rules = [
      "d /home/evaluator/.cache 0755 evaluator users"
      "d /home/evaluator/.cache/nix 0755 evaluator users"
    ];
    services.evix = {
      enable = true;
      daemon.enable = true;
    };
  };
}
