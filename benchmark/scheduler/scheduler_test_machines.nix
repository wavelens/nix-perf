# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  builderCount,
  coresPerBuilder,
}:
let
  configuration.system.extraDependencies = [
    pkgs.coreutils
    pkgs.util-linux
  ];
in
{
  server = {
    inherit configuration;
    cpuCores = 4;
    memoryMiB = 8 * 1024;
    diskMiB = 32 * 1024;
  };
  builder = {
    machineCount = builderCount;
    cpuCores = coresPerBuilder;
    memoryMiB = 8 * 1024;
    diskMiB = 16 * 1024;
    configuration.imports = [
      configuration
      ./build_process_log.nix
    ];
  };
}
