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
  shortPackageSeconds = 60;
  longPackageSeconds = 240;

  repositoryNames = lib.mapCartesianProduct ({ round, commit }: "round${round}-commit${commit}") {
    round = map toString (lib.range 1 3);
    commit = map toString (lib.range 1 builderCount);
  };
in
{
  name = "Server Restart Test";
  description = "The CI server shuts down while ${
    toString (builderCount * coresPerBuilder)
  } packages build and starts again after a minute. The builders keep running. The results show how much build time is lost.";
  steps = [
    ../../running_build_count_steps.py
    ./server_restart_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo {
    inherit pkgs;
    packagesByRepo = lib.genAttrs repositoryNames (
      repositoryName:
      map (number: {
        name = "${repositoryName}-${toString number}";
        kind = "sleep";
        seconds = if number <= coresPerBuilder / 2 then shortPackageSeconds else longPackageSeconds;
      }) (lib.range 1 coresPerBuilder)
    );
  };
  inherit repositoryNames;
  testUseCapacityScheduler = true;
  machines = import ../../scheduler_test_machines.nix { inherit pkgs builderCount coresPerBuilder; };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    seconds_from_server_shutdown_until_packages_finished.relevanceDescription = "CI servers restart for every system update. This is the time until developers get the result of a commit that was building. About ${
      toString (longPackageSeconds - 20)
    } seconds is the best possible result. Builds that have to start again add to it.";
    used_share_of_needed_builder_time = {
      unit = "%";
      relevanceDescription = "A repeated build costs builder time that other commits need. 100% means that no build was repeated. Large packages can lose hours.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "Half of the packages wait for ${toString shortPackageSeconds} seconds and end while the server is off. The other half waits for ${toString longPackageSeconds} seconds and is still running when the server is back. The shutdown starts 20 seconds after the last build started."
    "Without any lost build time, the packages are finished about ${
      toString (longPackageSeconds - 20)
    } seconds after the shutdown. The loss is larger for packages with longer builds."
    "The server shuts down normally and is off for 60 seconds. The CI services and the nix build commands get the usual stop signal first. A crash or a power failure can have other results. In a trial where the nix build commands of grey-havens ended without this signal, its reservations stayed in Slurm and blocked the builders until the end of the trial."
    "Hydra and Gradient continue the commits without help after the start. Nix, nix-grpc-store, tribuchet and grey-havens need the same nix build commands again. The test starts them as soon as the server is ready, which is faster than a person. The commands of nix-grpc-store, tribuchet and grey-havens only start after all builders are connected to the server. This wait is part of the measured time."
    "The time is the median of 3 restarts per measurement. The builder time is their mean, so it includes builds that are only repeated after one of the restarts. Each restart uses new packages."
    "There is one commit per builder because grey-havens reserves a whole builder for each commit in this benchmark."
    "All packages run when the server shuts down, except with tribuchet. It reserves one more package for a builder without free CPU cores, so a few packages can wait while the other builder has free cores. The test doesn't show what happens to a longer queue."
    "All virtual machines run on the same computer. They start faster than most real servers."
  ];
}
