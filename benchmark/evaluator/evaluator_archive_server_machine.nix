# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ archives, delayMs }:
{
  cpuCores = 4;
  memoryMiB = 4096;
  configuration = {
    imports = [
      (import ../../nix/machines/network_delay_before_service.nix {
        inherit delayMs;
        serviceName = "nginx";
        networkSpeed = "1gbit";
      })
    ];
    services.nginx = {
      enable = true;
      virtualHosts.default = {
        default = true;
        root = archives;
        extraConfig = "access_log /var/log/nginx/access.log;";
      };
    };
  };
}
