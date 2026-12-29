# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs }:
{
  server = {
    cpuCores = 4;
    memoryMiB = 16 * 1024;
    diskMiB = 32 * 1024;
  };
  builder = {
    cpuCores = 2;
    memoryMiB = 4 * 1024;
    diskMiB = 32 * 1024;
  };
  client = {
    cpuCores = 4;
    memoryMiB = 8 * 1024;
    diskMiB = 16 * 1024;
    configuration = {
      environment.etc.remote-cache-signing-key.text =
        (import ./simulated_remote_cache.nix { inherit pkgs; }).signingKey;
      nix.settings = {
        max-jobs = 4;
        extra-sandbox-paths = [ "/remote-cache-package-builds-allowed=${pkgs.emptyFile}" ];
      };
    };
  };
}
