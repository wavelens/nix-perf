# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  packageCount ? 100,
  linesPerFile ? 5000,
  ...
}:
let
  totalLines = toString (packageCount * linesPerFile);
in
{
  name = "Regular Expression Speed Test";
  description = "Evaluate ${toString packageCount} packages that each read a file with ${toString linesPerFile} lines in the format of `requirements.txt`. The flake splits the text into lines with `builtins.split` and reads every line with `builtins.match`. The results show how long an evaluator needs for these regular expressions, compared to the same files with `builtins.split` only and without regular expressions.";
  steps = [
    ../../evaluator_test_steps.py
    (import ../../evaluation_timing_constants.nix {
      repositoryTestStates = {
        with-regex = [
          "first_eval"
          "half_of_graph_known"
          "whole_graph_known"
          "same_commit"
        ];
        split-only = [ "whole_graph_known" ];
        without-regex = [
          "first_eval"
          "whole_graph_known"
        ];
      };
      dependencyCountsByRepo = {
        with-regex = 0;
        split-only = 0;
        without-regex = 0;
      };
      newDrvCountByState = {
        first_eval = packageCount;
        half_of_graph_known = packageCount / 2;
        whole_graph_known = 0;
        same_commit = 0;
      };
    })
    ../../evaluation_timing_steps.py
  ];
  flake = lib-perf.writeRequirementsFileJobFlakeRepo { inherit pkgs packageCount linesPerFile; };
  repositoryNames = [
    "with-regex"
    "split-only"
    "without-regex"
  ];
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "evaluating-nix-code";
    metric = "with_regex_first_eval_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    with_regex_first_eval_seconds = "Nix can read JSON and TOML itself. For other formats, such as `requirements.txt` or `.gitignore`, projects often use regular expressions during the evaluation.";
    with_regex_half_of_graph_known_seconds = "This is the case for a normal commit that changes half of the packages. A tool without saved results reads all lines again, but writes only the .drv files of the changed packages.";
    with_regex_whole_graph_known_seconds = "This is the case for commits that change only documentation. A tool without saved results reads all lines again, but writes no .drv files.";
    with_regex_same_commit_seconds = "CI systems and developers often evaluate the same commit again. A tool with an evaluation cache can return the saved result without the regular expressions.";
    split_only_whole_graph_known_seconds = "The flake only splits the text into lines, after a commit that changes only documentation. The difference to the result without regular expressions is the time for `builtins.split`. The difference to the result with both is the time for `builtins.match`.";
    without_regex_first_eval_seconds = "The same new packages, but the flake only reads the files. The difference to the first evaluation with regular expressions is the time that they cost.";
    without_regex_whole_graph_known_seconds = "The same files without regular expressions, after a commit that changes only documentation. The difference to the result with regular expressions is the time that they cost.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = import ../../evaluator_cache_limits.nix ++ [
    "All files together have ${totalLines} lines with about 110 characters each. Every line has a different package name and checksum. The commits change the version of the packages, but not the files."
    "The flake uses two simple regular expressions. The one for the lines has three groups and matches every line. Expressions that try many possibilities can take much longer."
    "The time with regular expressions also includes work with the results, such as creating lists and joining the texts."
    "`nix` and `iets` read the files directly from the Git repository. The other tools first copy the whole repository into the Nix store. The results without regular expressions include this copy."
    "Gradient is a server and also saves the packages in its database and the .drv files in its binary cache. Its time includes this work."
    "The packages have no dependencies and use no nixpkgs code. Nothing is built."
    "All packages of the first evaluation are new, but the Nix store already contains packages of earlier rounds. Every result is the median of 3 rounds. The machine is idle before each evaluation."
  ];
}
