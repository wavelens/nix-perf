# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  lib,
  firstEvaluation,
  partOfGraphKnown,
  testLimits,
}:
{
  steps = [
    ./evaluator_test_steps.py
    ./known_graph_timing_steps.py
  ];
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics =
    lib.mapAttrs
      (_: relevanceDescription: {
        inherit relevanceDescription;
      })
      {
        first_eval_seconds = firstEvaluation;
        eval_seconds_part_of_graph_known = partOfGraphKnown;
        eval_seconds_whole_graph_known = "Many commits change only documentation or settings. A tool still has to evaluate the new commit before it knows that no package changed.";
        same_commit_eval_seconds = "CI systems and developers often evaluate the same commit again. A tool with an evaluation cache can return the saved result.";
      };
  knownLimits = testLimits ++ [
    "The first evaluation happens once per measurement. The other values are the median of 3 rounds."
    "`nix` runs `nix path-info --derivation` with the address of every job, because `nix eval` doesn't use the evaluation cache. One process evaluates all jobs on one CPU core."
    "`iets` runs `iets build --no-build`, because `iets eval-jobs` doesn't use the evaluation cache. This command prints no .drv paths, so for `iets` the test only checks that all .drv files exist. After a commit that changes no package, these files exist already, so the test can't notice a wrong result of `iets` there. For the other tools it also checks that they report the .drv file of every job."
    "`fix` runs without its option `--incremental`, which is off by default. In a trial with the monorepo, the option made repeated evaluations of the same commit slower than the first one and saved 9 GB of data. `fix` uses one process with one thread per CPU core."
    "`fix` and `nix-eval-jobs` have no evaluation cache that works with these commands. They evaluate everything again for the same commit."
    "`nix-eval-jobs`, evix and Gradient split the jobs across one worker process per CPU core. `iets` uses one thread per CPU core."
    "evix runs with its daemon and `--replay`. The daemon doesn't check for changes, which is safe because the address of the flake contains the commit."
    "Every command line tool gets an address with the commit, for example `git+file:///srv/git/monorepo?rev=<commit>`. With a plain folder path, tools also search every file for uncommitted changes and `iets` can't save its evaluation cache for a repository as large as nixpkgs."
  ];
}
