# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, inputs, ... }:
let
  package = inputs.iets.packages.${pkgs.stdenv.hostPlatform.system}.default;
in
{
  version = package.version;
  actions = [
    ../../command_line_evaluator_actions.py
    ./actions.py
  ];
  machines.client.environment.systemPackages = [ package ];
}
