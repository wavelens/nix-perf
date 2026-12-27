# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  importCountsByRepo = {
    few-imports = 40;
    many-imports = 240;
  };
  nixpkgsArchive = pkgs.runCommand "nixpkgs-archive" { } ''
    mkdir $out
    tar --create --gzip --file=$out/nixpkgs.tar.gz --sort=name --mode=u+w --transform='s,^\.,nixpkgs,' \
      --directory=${pkgs.path} .
  '';
in
{
  name = "Repeated Nixpkgs Import Speed Test";
  description = "Evaluate ${toString importCountsByRepo.many-imports} jobs that each import nixpkgs with their own overlay. The result is the additional time per import compared to ${toString importCountsByRepo.few-imports} jobs.";
  steps = [
    ../../evaluator_test_steps.py
    ./import_timing_steps.py
  ];
  flake = lib-perf.writeOverlayJobFlakeRepo { inherit pkgs importCountsByRepo; };
  repositoryNames = lib.attrNames importCountsByRepo;
  machines.client = lib.recursiveUpdate (import ../../evaluator_machine.nix) {
    configuration.systemd.services.nixpkgs-archive = {
      wantedBy = [ "multi-user.target" ];
      serviceConfig.ExecStart = "${lib.getExe pkgs.darkhttpd} ${nixpkgsArchive} --port 8000";
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    additional_elapsed_ms_per_import = {
      unit = "ms/import";
      relevanceDescription = "Many flakes import nixpkgs multiple times, for example once per flake input. Every further import adds this time to the wait.";
    };
    additional_cpu_ms_per_import = {
      unit = "ms/import";
      relevanceDescription = "Parallel workers cut the wait time, but they don't reduce the work. The CPU time shows how much of a CI machine each additional import uses.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "Every job is the package `hello` with a different name. Every commit changes a text in all jobs. Every import also includes the evaluation of `hello` and its dependencies. The tools check with the Nix daemon that their .drv files exist and write one new file. Packages with more dependencies take more time."
    "nixpkgs is a locked flake input that never changes. It is in the Nix store before the measurement. The result leaves out the program startup and the first read of the nixpkgs files."
    "`nix` evaluates all jobs in one process on one CPU core. `fix` uses one process with one thread per CPU core. The other tools split the jobs across one worker process per CPU core. Both shorten the elapsed time."
    "Every measurement uses 5 commits per flake and takes the median."
    "The CPU time covers the whole virtual machine. For Gradient this includes its server and database."
    "`nix`, `nix-eval-jobs` and `evix` use the evaluator of Nix 2.35. Gradient uses the one of Nix 2.36 with its own changes. `iets` and `fix` have their own evaluators."
    "Single measurements on shared computers vary a lot. One Gradient run took 80 ms per import. The next run took 46 ms. nix-eval-jobs took 38 ms and 55 ms. Compare tools with similar results only after multiple measurements."
  ];
}
