# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  freeDiskMiB = 300;
in
import ../../builder_with_little_disk_space.nix {
  inherit
    pkgs
    lib
    lib-perf
    freeDiskMiB
    ;
  name = "Builder Disk Full Before Build Test";
  description = "One of two builders has almost no free disk space when a commit arrives. No package of the commit can be built there. The result shows how long the scheduler needs until all packages are built.";
  relevanceDescription = "Old build results fill the disks of builders. If the scheduler still sends packages to a builder with a full disk, their builds fail although the code is fine and the developer has to start the commit again.";
  startedBuildsRelevanceDescription = "Shows whether the scheduler avoids a builder without enough disk space or only repeats failed builds. A build can fill the disk only after hours of work and that time is lost. 1 is the best result.";
  knownLimits = [
    "The first builder has ${toString freeDiskMiB} MiB of free disk space for more than a minute before the commit arrives, so that every scheduler can learn about it."
  ];
}
