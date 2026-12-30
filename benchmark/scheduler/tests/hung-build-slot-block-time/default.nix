# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  coresPerBuilder = 4;
  roundCount = 5;
  silentBuildTimeout = 40;
  buildTimeout = 80;
  limitSecondsByCase = {
    silent = silentBuildTimeout;
    printing = buildTimeout;
  };

  mkCommits =
    { case, round }:
    let
      mkPackages =
        commit: package:
        lib.nameValuePair "${case}${round}-${commit}" (
          map (number: package // { name = "${case}${round}-${commit}-${toString number}"; }) (
            lib.range 1 coresPerBuilder
          )
        );
    in
    [
      (mkPackages "hung" {
        kind = "hang";
        printOutput = case == "printing";
      })
      (mkPackages "waiting" {
        kind = "sleep";
        seconds = 0;
      })
    ];

  packagesByRepo = lib.listToAttrs (
    lib.concatLists (
      lib.mapCartesianProduct mkCommits {
        case = lib.attrNames limitSecondsByCase;
        round = map toString (lib.range 1 roundCount);
      }
    )
  );

  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs coresPerBuilder;
    builderCount = 1;
  };
  buildTimeLimits = import ./scheduler_build_time_limits.nix {
    inherit silentBuildTimeout buildTimeout;
  };
in
{
  name = "Hung Build Test";
  description = "All ${toString coresPerBuilder} build slots run builds that never end. Then a second commit arrives. The scheduler stops a build after ${toString silentBuildTimeout} seconds without output or after ${toString buildTimeout} seconds in total. The results show how long the build slots are blocked until the first package of the second commit starts.";
  steps = [
    ../../build_attempt_steps.py
    (builtins.toFile "hung_build_constants.py" ''
      ROUND_COUNT = ${toString roundCount}
      LIMIT_SECONDS_BY_CASE = ${builtins.toJSON limitSecondsByCase}
    '')
    ./hung_build_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  machines = lib.mapAttrs (
    _: machine:
    machine
    // {
      configuration.imports = [
        machine.configuration
        buildTimeLimits
      ];
    }
  ) machines;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    build_slot_blocked_by_silent_build_seconds.relevanceDescription = "A build can hang, for example because a test waits for an answer that never comes. Until the scheduler stops it, no other package can use its build slot. ${toString silentBuildTimeout} seconds of this time are the limit for builds without output. The rest is the time that the scheduler needs to stop the build and start the next package.";
    build_slot_blocked_by_printing_build_seconds.relevanceDescription = "A build that repeats the same message forever never reaches the limit without output. Only the limit for the whole build can stop it. This limit is ${toString buildTimeout} seconds of this time.";
    hung_build_starts_per_commit = {
      unit = "builds";
      relevanceDescription = "Each commit has ${toString coresPerBuilder} hung builds, so ${toString coresPerBuilder} is the best possible value. A higher value means that the scheduler started builds again after their time limit. Each of these builds blocks a build slot for another time limit.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "Each measurement has ${toString roundCount} rounds for both kinds of builds, always with new packages. The times are medians. The number of started builds is an average."
    "The builder records the start of every build with its own clock. The time starts with the first hung build and ends with the first package of the second commit. A scheduler that counts the limit from the preparation of the build can be slightly faster than the limit."
    "The limits are much shorter than in practice, where an hour or more is common, to keep the test short."
    "The builds start a second process in the background and ignore the signal SIGTERM. The test fails if one of these processes still runs long after the round."
    "The test uses the limits for all packages. Hydra and Gradient can also set them for a single package. For tribuchet, only the program on the builder gets the limits. Nix on the server would count the time in the queue as time without output."
    "Nix, nix-grpc-store, tribuchet and grey-havens get one nix build command per commit. When Nix waits for a build slot that another command uses, it checks only every 5 seconds whether the slot is free. This time counts."
    "grey-havens reserves a whole builder for each commit in this benchmark. The second commit starts only when the first one has ended."
    "Hydra can start a hung build again right after its time limit, although it already reported the commit as failed. The times cover only the first free build slot, so they don't show this. The number of started builds does. The next round starts only after these builds have ended too."
  ];
}
