# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  packagesPerCommit = 90;
  coresPerBuilder = 4;
in
{
  name = "Returning Builder Test";
  description = "One of two builders is off while two commits with ${toString packagesPerCommit} packages each fill the queue. Then this builder starts again. The result shows the time from the moment its network is ready until its first build.";
  steps = [
    ../../build_attempt_steps.py
    ./builder_return_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo {
    inherit pkgs;
    packagesByRepo = lib.genAttrs [ "commit-1" "commit-2" ] (
      commit:
      map (number: {
        name = "${commit}-wait-${toString number}";
        kind = "sleep";
        seconds = 5 + lib.mod (number * 7) 11;
      }) (lib.range 1 packagesPerCommit)
    );
  };
  repositoryNames = [
    "commit-1"
    "commit-2"
  ];
  testUseCapacityScheduler = true;
  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs coresPerBuilder;
    builderCount = 2;
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics.builder_network_ready_to_first_build_seconds.relevanceDescription = "Many teams turn builders off when there is no work, or restart them for updates. Until a returned builder gets its first build, it costs money and the queue doesn't get shorter.";
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "The time starts when systemd on the builder reaches network.target. The start of the virtual machine before that isn't included."
    "The scheduler already knows the builder. The test doesn't add a new builder to its settings."
    "The builder shuts down normally before the commits arrive, so no build is lost. It starts again as soon as the other builder works on ${toString coresPerBuilder} packages at the same time."
    "Each builder has ${toString coresPerBuilder} CPU cores and can build ${toString coresPerBuilder} packages at the same time. Every package waits for 5 to 15 seconds, so the builds end at different times. Nix looks for a free builder when one of its builds ends."
    "There are two commits because grey-havens builds a whole commit on one builder. The second commit has to wait until a builder is free."
    "grey-havens: a builder reports to Slurm that it is off when it shuts down and Slurm uses it again as soon as it is back (ReturnToService=2). With the default settings of Slurm, a restarted builder stays unused until an admin enables it."
    "nix-grpc-store: In some rounds the scheduler assigns packages to the returned builder right away, but no build request arrives at that builder. The builds come back to the scheduler after 60 seconds and the first build starts only after that."
    "The measurement counts as failed if the returned builder gets no build before the other builder has built everything."
    "The result is the average of 3 rounds, because the first build of some schedulers starts early in one round and late in the next."
    "All virtual machines run on the same computer."
  ];
}
