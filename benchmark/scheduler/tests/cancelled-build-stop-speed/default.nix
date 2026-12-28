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
  coresPerBuilder = 8;
  packagesPerCommit = 2000;
  minutesPerPackage = 5;
  roundCount = 10;

  repositoryNames = lib.mapCartesianProduct ({ round, commit }: "round${round}-commit${commit}") {
    round = map toString (lib.range 1 roundCount);
    commit = map toString (lib.range 1 builderCount);
  };
in
{
  name = "Cancelled Commit Test";
  description = "Two commits with ${toString packagesPerCommit} packages each are in the queue and use all build slots. Then both commits are cancelled at the same time. The results are the time until their last build has stopped on the builders and the time that cancelled builds still ran in total.";
  steps = [
    ../../running_build_count_steps.py
    ./cancelled_build_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo {
    inherit pkgs;
    packagesByRepo = lib.genAttrs repositoryNames (
      repositoryName:
      map (number: {
        name = "${repositoryName}-${toString number}";
        kind = "sleep";
        seconds = minutesPerPackage * 60;
      }) (lib.range 1 packagesPerCommit)
    );
  };
  inherit repositoryNames;
  testUseCapacityScheduler = true;
  machines = import ../../scheduler_test_machines.nix { inherit pkgs builderCount coresPerBuilder; };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    seconds_until_cancelled_builds_stopped.relevanceDescription = "Developers often push a fix right after a broken commit. If the builds of the old commit continue, they block the builders and the fix has to wait.";
    seconds_on_cancelled_builds_after_cancel.relevanceDescription = "Shows the builder time that is lost on commits nobody needs anymore. A single build that misses the cancellation runs to its end and can block a build slot for hours.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 75;
  knownLimits = [
    "Each package waits for ${toString minutesPerPackage} minutes and uses almost no CPU time. A scheduler that lets running builds finish needs almost ${toString minutesPerPackage} minutes."
    "Each measurement cancels ${toString roundCount} times and uses new packages each time. The stop time is the median, so a single build that was never cancelled doesn't change it. The time spent on cancelled builds is the mean and does include such a build. It counts 16 builds that run for one second as 16 seconds."
    "Nix, nix-grpc-store, tribuchet and grey-havens get the same signal as from Ctrl+C in the terminal of their nix build command. Hydra and Gradient get the cancel request of their web API. Both commits are cancelled at the same time."
    "The time starts right before the cancellation and includes sending it. A script on every builder looks for running builds about every 0.05 seconds. A stop time below 0.15 seconds only shows that the builds stopped almost at once."
    "Each build is one process that ends at once. Real builds can have many processes and take longer to stop."
    "The cancellation starts when the tool has queued all packages of both commits and all build slots are in use. nix-grpc-store queues only 64 packages per commit at a time. The remaining packages wait inside its nix build command. tribuchet queues twice as many packages per commit as all builders can build at the same time. A scheduler can still start waiting packages until it has handled the cancellation. The result includes the time until these builds have stopped too."
    "tribuchet lets a running build continue for 10 seconds after its nix build command has ended, so the build survives a short interruption. This time has no setting."
    "Hydra can't handle a cancellation while it loads a new commit into its queue. This test doesn't measure that. In trials that didn't wait for the end of the loading, single cancellations took up to 29 seconds."
    "It can be useful to let builds finish if another commit needs the same packages. In this test, no other commit needs them."
    "There is one commit per builder because grey-havens reserves a whole builder for each commit in this benchmark."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
