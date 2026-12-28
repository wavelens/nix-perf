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
  knownLimits =
    testLimits
    ++ import ./evaluator_cache_limits.nix
    ++ [
      "The evaluation without known .drv files happens once per measurement. All other results are the median of 3 rounds."
      "Every command line tool gets an address with the commit, for example `git+file:///srv/git/monorepo?rev=<commit>`. With a plain folder path, tools also search every file for uncommitted changes and `iets` can't save its evaluation cache for a repository as large as nixpkgs."
    ];
}
