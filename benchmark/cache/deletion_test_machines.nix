# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib }:
let
  storage = import ./cache_storage.nix { inherit pkgs lib; };
in
{
  server = {
    cpuCores = 4;
    memoryMiB = 32 * 1024;
    diskMiB = 32 * 1024;
  };
  storage = {
    cpuCores = 4;
    memoryMiB = 8 * 1024;
    diskMiB = 32 * 1024;
    configuration = storage.garageSettings { storageVmDelayMs = 0; };
  };
  client = {
    cpuCores = 4;
    memoryMiB = 8 * 1024;
    diskMiB = 16 * 1024;
    configuration.environment = {
      etc."dependent-random-packages.nix".source = ./dependent_random_packages.nix;
      systemPackages = [
        pkgs.jq
        pkgs.openssl
      ];
    };
  };
}
