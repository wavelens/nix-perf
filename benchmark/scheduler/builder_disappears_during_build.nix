# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  name,
  description,
  destroyBuilderSteps,
  knownLimits,
}:
let
  packageCount = 8;
  packageSeconds = 120;
  timeoutMinutes = 30;
in
{
  inherit name description;
  steps = [
    ./build_attempt_steps.py
    destroyBuilderSteps
    ./busiest_builder_removal_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo {
    inherit pkgs;
    packagesByRepo.flake1 = map (number: {
      name = "wait-${toString number}";
      kind = "sleep";
      seconds = packageSeconds;
    }) (lib.range 1 packageCount);
  };
  testUseCapacityScheduler = true;
  machines = import ./scheduler_test_machines.nix {
    inherit pkgs;
    builderCount = 2;
    coresPerBuilder = packageCount;
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics.seconds_from_builder_gone_until_packages_built.relevanceDescription = "Builders restart for updates, get replaced or fail. This is the time until developers get the result of a commit that was building. One build takes ${toString packageSeconds} seconds. Any additional time passes until the scheduler notices the loss and starts the lost builds on another builder.";
  timeoutSeconds = timeoutMinutes * 60;
  expectedMeasurementMinutes = 20;
  knownLimits = knownLimits ++ [
    "The scheduler has to start the lost builds again without help. The measurement counts as failed if the commit fails or isn't built after ${toString timeoutMinutes} minutes."
    "The commit has ${toString packageCount} packages that wait for ${toString packageSeconds} seconds each. The builder disappears 10 seconds after the last of them started. Each builder has ${toString packageCount} CPU cores and can build ${toString packageCount} packages at the same time."
    "The number of lost builds depends on the scheduler. Most schedulers split the packages between both builders. grey-havens builds the whole commit on one builder, so it loses all ${toString packageCount} builds."
    "The tools keep their default times for the detection of a lost builder and for the wait before the next attempt. Shorter times can give better results, but they can also stop builds after a short network problem."
    "nix-grpc-store keeps the builds of a lost builder for 60 seconds in case it comes back, but by default its client gives up after about 20 seconds and the commit fails. The benchmark therefore sets `reschedule-retries` to 20 instead of 8, so that the client waits long enough."
    "Hydra looks for free builders every second instead of every 120 seconds and Slurm, which grey-havens uses, looks for waiting jobs every second instead of its defaults of 30 and 60 seconds. With their defaults, a lost build can start later."
    "The lost builder doesn't come back. The test doesn't show what happens after a short network problem or a quick restart."
    "All virtual machines run on the same computer."
  ];
}
