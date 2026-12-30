# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  builderCount = 2;
  coresPerBuilder = 4;
  secondsUntilFailure = 30;

  packagesByRepo.flake1 = [
    {
      name = "application";
      kind = "sleep";
      seconds = 0;
      dependenciesWithoutJob = [
        {
          name = "broken-library";
          kind = "failure";
          seconds = secondsUntilFailure;
          isShared = true;
        }
      ];
    }
    {
      name = "independent-package";
      kind = "sleep";
      seconds = 0;
    }
  ];
in
{
  name = "Broken Package Rebuild Test";
  description = "A commit needs a library whose build fails after ${toString secondsUntilFailure} seconds. The next three commits change other packages but still need the same broken library. The results show how often the builders build the library and how long each commit takes until the scheduler reports the failure.";
  steps = [
    ../../build_attempt_steps.py
    (builtins.toFile "broken_package_constants.py" "SECONDS_UNTIL_FAILURE = ${toString secondsUntilFailure}\n")
    ./broken_package_build_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  testUseCapacityScheduler = true;
  machines = import ../../scheduler_test_machines.nix { inherit pkgs builderCount coresPerBuilder; };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    unchanged_broken_package_build_count_for_four_commits = {
      unit = "builds";
      relevanceDescription = "A broken package often stays broken for several commits. With 4 builds, every commit builds it again and blocks a build slot until it fails. With 1 build, the scheduler remembers the failure. The disadvantage: a package that failed by chance also stays failed until somebody starts it again.";
    };
    broken_package_first_commit_failure_seconds.relevanceDescription = "Shows how long the first commit with the broken package takes. No scheduler can be faster than ${toString secondsUntilFailure} seconds here.";
    broken_package_next_commit_failure_seconds.relevanceDescription = "Shows how long developers wait for the result of a commit that can't succeed because of an older failure. A scheduler that builds the package again needs at least ${toString secondsUntilFailure} seconds.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = [
    "Each measurement has 3 rounds, each with a new broken library and four commits one after another. The number of builds is the average of all rounds. The times are medians."
    "The time starts when the tool gets the task to build the commit and includes the evaluation. It ends when Hydra or Gradient has reported the final result and the error messages, or when the command of Nix, nix-grpc-store, tribuchet or grey-havens ends."
    "The library fails with a normal error (exit code 1). Failures of a builder, such as a full disk or a lost connection, aren't tested."
    "The library isn't a job of the flake. Hydra and Gradient could otherwise reuse the job of the previous commit because it is unchanged."
    "Every commit also contains an independent package that builds without an error. The test fails if it is missing, so a commit can't fail for another reason, such as an error in the evaluation."
    "The commits arrive one after another. Commits that need the broken library at the same time aren't tested."
    "Nix, nix-grpc-store, tribuchet and grey-havens get one nix build command per commit."
    "The test asks Hydra and Gradient for the result with pauses that grow with the waiting time. The measured time can be up to 1% or 0.1 seconds too long, whichever is more."
    "Gradient builds a failed package again for every new evaluation by default. Its task option `retry_failed_builds = false` turns this off. The test keeps the default of each tool."
    "Hydra has a database table for failed builds, but its new queue runner, written in Rust, never fills it. The test uses this queue runner."
    "Every build starts a small program first. Each builder records when this program starts, which gives the number of builds."
  ];
}
