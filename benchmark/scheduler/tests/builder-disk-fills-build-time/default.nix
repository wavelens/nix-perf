# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  freeDiskMiB = 1792;
in
import ../../builder_with_little_disk_space.nix {
  inherit
    pkgs
    lib
    lib-perf
    freeDiskMiB
    ;
  name = "Builder Disk Fills During Build Test";
  description = "One of two builders has enough free disk space for one package, but it can build four at the same time. The disk becomes full and a build fails. The result shows how long the scheduler needs until all packages of the commit are built.";
  relevanceDescription = "Large builds can fill the disk of a builder that had enough free space before. The build then fails although the code is fine. A good scheduler builds the package again and a short wait before that gives developers their result earlier.";
  startedBuildsRelevanceDescription = "Shows how many builds the scheduler repeats after the disk is full. A real build can run for hours before that and this time is lost. A scheduler that uses all build slots gets 1.375, because three of the eight packages fail once. A higher value means that repeated builds failed again.";
  knownLimits = [
    "The first builder has ${toString freeDiskMiB} MiB of free disk space when the commit arrives. If it gets four packages, three builds fail. Fewer fail if it gets fewer packages."
    "A build that runs out of disk space first uses all of the remaining space. Nix checks the free space after a failed build, to tell a full disk from a mistake in the package. With tribuchet, Nix checks the disk of the server instead, so the scheduler doesn't notice the full disk of the builder."
  ];
}
