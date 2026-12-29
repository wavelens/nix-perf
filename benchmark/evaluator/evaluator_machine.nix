# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  cpuCores = 8;
  memoryMiB = 48 * 1024;
  diskMiB = 40 * 1024;
  configuration = {
    imports = [ ({ pkgs, ... }: { environment.systemPackages = [ pkgs.sqlite ]; }) ];
    users.users.evaluator.isNormalUser = true;
  };
}
