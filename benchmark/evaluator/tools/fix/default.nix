# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, inputs, ... }:
let
  package = inputs.fix.packages.${pkgs.stdenv.hostPlatform.system}.default;
in
{
  version = "${package.version} ${inputs.fix.shortRev}";
  actions = [
    ../../command_line_evaluator_actions.py
    ./actions.py
  ];
  machines.client.environment.systemPackages = [ package ];
}
