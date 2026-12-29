# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
import ../../builder_disappears_during_build.nix {
  inherit pkgs lib lib-perf;
  name = "Builder Power Loss Test";
  description = "The builder with the most running packages loses its power while a commit builds, so it can't tell the server. A second builder keeps running and has enough free build slots. The result shows how long the commit takes from then on.";
  destroyBuilderSteps = ./power_loss_steps.py;
  knownLimits = [
    "The virtual machine ends at once and its network connections stay open on the server. A builder with a crashed kernel or a broken network connection looks the same to the server."
    "Nix and grey-havens connect to the builders over SSH with the default settings of OpenSSH, which don't check whether a silent builder is still there. The SSH option ServerAliveInterval can change that."
  ];
}
