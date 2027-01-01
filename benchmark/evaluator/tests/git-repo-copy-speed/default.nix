# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
{
  name = "Git Repository Copy Speed Test";
  description = "Evaluate a flake in a Git repository with 50,000 files of 4 KiB. The result is the additional time compared to a repository with 2 files.";
  steps = [
    ../../evaluator_test_steps.py
    ./large_repo_timing_test.py
  ];
  flake = lib-perf.writeSelfSourceJobFlake pkgs;
  repositoryNames = [
    "few-files"
    "many-files"
  ];
  machines.client = lib.recursiveUpdate (import ../../evaluator_machine.nix) {
    configuration.environment.systemPackages = [ pkgs.openssl ];
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "repositories-and-inputs";
    metric = "first_eval_us_per_file";
    includesEvaluation = true;
  };
  metrics =
    lib.mapAttrs
      (_: relevanceDescription: {
        inherit relevanceDescription;
        unit = "µs/file";
      })
      {
        first_eval_us_per_file = "Nix copies the repository into its store before it evaluates a flake. In a large repository, the first evaluation waits for this copy.";
        eval_us_per_file_after_one_file_commit = "Developers and CI systems evaluate after every commit. This value shows whether a change of one file costs a copy of the whole repository.";
      };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 5;
  knownLimits = [
    "The time after a commit that changes one file is also divided by the number of all files."
    "The files contain random text in 200 folders. Real repositories mix small and large files."
    "The only package of the flake needs the path of the repository in the Nix store, so no tool can skip the copy."
    "Gradient is a server and fetches the repository from a Git server on the same machine for every commit. It also compresses the repository and saves it in its binary cache before it reports the evaluation as finished. The other tools read the repository from the disk and only copy it into the Nix store. The repository has only a few commits and Git packed its files into one archive like after a clone. A long history can make the download slower."
    "Tools that use the Git code of Nix differ only in the work around it."
    "evix runs with its daemon and `--replay`. The daemon doesn't check for changes, which is safe because the address of the flake contains the commit."
  ];
}
