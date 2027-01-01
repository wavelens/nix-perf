# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  lib,
  pkgs,
  lib-perf,
  commitCount ? 1000000,
  ...
}:
let
  commitCounts = {
    short-history = 1;
    long-history = commitCount;
  };
in
{
  name = "Long Git History Test";
  description = "Evaluate a small flake in a Git repository with ${toString commitCount} commits, compared to the same flake in a repository with a few commits.";
  steps = [
    ../../evaluator_test_steps.py
    ./long_git_history_steps.py
  ];
  flake = lib-perf.writeSelfSourceJobFlake pkgs;
  repositoryNames = lib.attrNames commitCounts;
  machines.client = lib.recursiveUpdate (import ../../evaluator_machine.nix) {
    configuration.environment.etc."commit-counts.json".text = builtins.toJSON commitCounts;
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "repositories-and-inputs";
    metric = "long_history_new_commit_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    long_history_first_evaluation_seconds = "The first evaluation of a large project like nixpkgs, which has more than 1,100,000 commits.";
    long_history_new_commit_seconds = "Developers and CI systems evaluate after every commit. Some tools count all earlier commits again for each new one, even if the flake doesn't use this number.";
    long_history_same_commit_seconds = "Shows whether a tool remembers its work on the history when the same commit is evaluated again.";
    short_history_new_commit_seconds = "The same new commit in a repository with a few commits. The difference to the value for the long history is the time that the history costs.";
    short_history_same_commit_seconds = "The same repeated evaluation in a repository with a few commits.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = import ../../evaluator_one_job_limits.nix ++ [
    "Every result is the time of a whole evaluation. The first evaluation runs once per measurement. The other results are the medians of 5 commits."
    "The commits form one line without merges and each changes one small file. Real projects have merges and larger changes."
    "The repository has a commit graph file, which Git writes during its regular maintenance. Git can count commits faster with this file. Not all tools use it."
    "The flake has 3 small files and one job that uses the path of the repository, so the evaluation itself takes little time. There are no evaluations with partly known .drv files. The Derivation Graph Write Speed Test measures them."
    "The flake doesn't read `self.revCount`, the number of commits. `nix` counts the commits only for flakes that read it. `nix-eval-jobs` always counts them."
    "Gradient downloads only the newest commit from a Git server on the same machine. The other tools read the whole repository from the disk."
  ];
}
