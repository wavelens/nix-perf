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
  name = "Builder Shutdown Test";
  description = "The builder with the most running packages shuts down normally while a commit builds. A second builder keeps running and has enough free build slots. The result shows how long the commit takes from then on.";
  destroyBuilderSteps = ./shutdown_steps.py;
  knownLimits = [
    "The programs on the builder get the usual stop signal and can tell the server that they stop. systemd ends them after 90 seconds, so they can't finish the running builds first. nix-grpc-store may wait up to an hour for its running builds. This doesn't help here because the builds run in nix-daemon, which systemd stops at the same time."
  ];
}
