# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  name,
  description,
  relevanceDescription,
  startedBuildsRelevanceDescription,
  freeDiskMiB,
  knownLimits,
}:
let
  builderCount = 2;
  packageMiB = 1280;
  packageSeconds = 20;
  secondsBeforeDiskUse = 3;
  coresPerBuilder = 4;
  packageCount = builderCount * coresPerBuilder;
  timeoutMinutes = 30;
in
{
  inherit name description;
  steps = [
    (builtins.toFile "free_disk_space.py" "FREE_DISK_MIB = ${toString freeDiskMiB}\n")
    ./build_attempt_steps.py
    ./builder_disk_space_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo {
    inherit pkgs;
    packagesByRepo.flake1 = map (number: {
      name = "disk-${toString number}";
      kind = "disk";
      mebibytes = packageMiB;
      seconds = packageSeconds;
      inherit secondsBeforeDiskUse;
      secondsUntilFailure = number;
    }) (lib.range 1 packageCount);
  };
  testUseCapacityScheduler = true;
  machines = import ./scheduler_test_machines.nix {
    inherit pkgs builderCount coresPerBuilder;
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    seconds_until_packages_built = {
      inherit relevanceDescription;
    };
    started_builds_per_package = {
      unit = "builds per package";
      relevanceDescription = startedBuildsRelevanceDescription;
    };
  };
  timeoutSeconds = timeoutMinutes * 60;
  expectedMeasurementMinutes = 15;
  knownLimits = knownLimits ++ [
    "The scheduler has to build the commit without help. The measurement counts as failed if the commit fails or isn't built after ${toString timeoutMinutes} minutes."
    "The commit has ${toString packageCount} packages. The build of each package needs ${toString packageMiB} MiB on the disk and takes ${toString packageSeconds} seconds. The space is free again when the build ends. Each builder has ${toString coresPerBuilder} CPU cores and can build ${toString coresPerBuilder} packages at the same time. The other builder has about 15 GiB of free space. Together, the builders have exactly one build slot per package, so a scheduler that uses all slots also sends packages to the builder with little space."
    "The builds and the Nix store use the same disk."
    "The best possible time is ${toString (2 * packageSeconds)} seconds. The packages that don't fit on the first builder can start on the other one after ${toString packageSeconds} seconds, when its first packages are finished. The result shows a wait before the second try only if it's longer than that."
    "The builds need the disk space ${toString secondsBeforeDiskUse} seconds after their start. A build that finds the disk full fails 1 to ${toString packageCount} seconds later. Each package has a different delay, because Nix looks at the free space right after a build fails and another failed build could free space at that moment. Real builds often fail much later and lose more time."
    "`started_builds_per_package` doesn't count an attempt that fails in its first moment, because the disk has no space left to prepare the build or to record its start. Such an attempt costs almost no build time."
    "`builder1` has little free space. Nix and grey-havens have it first in their list of builders. With the other tools, the builders connect to the server and have no fixed order."
    "grey-havens builds the whole commit on one builder. In this test it chooses `builder1`, so all ${toString packageCount} packages go to the builder with little space and the other one stays unused."
    "The builds reserve the disk space without writing to it, so the speed of the disk doesn't matter."
    "A file outside the Nix store fills the disk. The garbage collection of Nix can't free this space."
    "Hydra, Gradient and nix-grpc-store send no more packages to a builder if its free disk space is below a limit. Nix, grey-havens and tribuchet have no such limit. The limit of nix-grpc-store is 1 GiB instead of its default of 10 GiB, because the disks in the benchmark only have 16 GiB."
    "All virtual machines run on the same computer."
  ];
}
