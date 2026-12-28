# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  serviceName,
  delayMs,
  networkSpeed ? null,
}:
{ pkgs, lib, ... }:
{
  systemd.services.delay-network-answers = lib.mkIf (delayMs > 0 || networkSpeed != null) {
    requiredBy = [ "${serviceName}.service" ];
    before = [ "${serviceName}.service" ];
    bindsTo = [ "sys-subsystem-net-devices-eth1.device" ];
    after = [
      "network.target"
      "sys-subsystem-net-devices-eth1.device"
    ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      # The default limit of 1000 packets can drop packets at this delay and limit the speed.
      ExecStart = "${pkgs.iproute2}/bin/tc qdisc add dev eth1 root netem delay ${toString delayMs}ms limit 1000000${
        lib.optionalString (networkSpeed != null) " rate ${networkSpeed}"
      }";
    };
  };
}
