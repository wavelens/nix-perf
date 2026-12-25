# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ lib, ... }:
let
  inherit (lib) mkOption types;
in
{
  options = {
    version = mkOption {
      type = types.nonEmptyStr;
      description = "Version of the tool that the report shows.";
    };

    machines = mkOption {
      type = types.attrsOf types.deferredModule;
      default = { };
      description = "NixOS configuration of the tool for each machine.";
    };

    actions = mkOption {
      type = types.path;
      description = "Python file with the functions that control the tool. The steps of a test can call them.";
    };
  };
}
