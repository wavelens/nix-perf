# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  lib,
  input,
  moduleCount,
  groupCount,
}:
let
  inherit (lib) mkOption types;

  genGroups =
    mkGroup:
    lib.genAttrs' (builtins.genList (group: group) groupCount) (
      group: lib.nameValuePair "group-${toString group}" (mkGroup group)
    );

  mkModule =
    number:
    { config, ... }:
    let
      nextModule = "module-${toString (if number + 1 == moduleCount then 0 else number + 1)}";
    in
    {
      options."module-${toString number}" = genGroups (_: {
        port = mkOption {
          type = types.int;
          default = 0;
        };
        address = mkOption {
          type = types.str;
          default = "";
        };
        packages = mkOption {
          type = types.listOf types.str;
          default = [ ];
        };
        environment = mkOption {
          type = types.attrsOf types.str;
          default = { };
        };
      });
      config = lib.mkMerge [
        {
          "module-${toString number}" = genGroups (group: {
            packages = lib.mkIf (config.${nextModule}."group-${toString group}".port > 0) [ input ];
          });
        }
        {
          ${nextModule} = genGroups (group: {
            port = 1024 + number + group;
            address = lib.mkForce "${input}:${
              toString config."module-${toString number}"."group-${toString group}".port
            }";
            packages = lib.mkBefore [ "${input}-${toString number}" ];
            environment = lib.mkDefault { address = "${input}-${toString group}"; };
          });
        }
      ];
    };
in
(lib.evalModules { modules = builtins.genList mkModule moduleCount; }).config
