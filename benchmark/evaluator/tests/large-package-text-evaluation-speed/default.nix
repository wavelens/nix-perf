# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  packageCount ? 200,
  largeTextKiB ? 1024,
  ...
}:
let
  smallTextKiB = 1;
in
{
  name = "Large Package Text Evaluation Speed Test";
  description = "Evaluate ${toString packageCount} packages that each contain a text of ${toString largeTextKiB} KiB in their .drv file. The results show how fast an evaluator handles these texts, compared to the same packages with ${toString smallTextKiB} KiB of text.";
  steps = [
    ../../evaluator_test_steps.py
    (import ../../evaluation_timing_constants.nix {
      repositoryTestStates = {
        large-text = [
          "first_eval"
          "half_of_graph_known"
          "whole_graph_known"
          "same_commit"
        ];
        small-text = [ "first_eval" ];
      };
      dependencyCountsByRepo = {
        large-text = 0;
        small-text = 0;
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
  flake = lib-perf.writePackageTextJobFlakeRepo {
    inherit pkgs packageCount;
    textKiBByRepo = {
      large-text = largeTextKiB;
      small-text = smallTextKiB;
    };
  };
  repositoryNames = [
    "large-text"
    "small-text"
  ];
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "writing-the-build-graph";
    metric = "large_text_first_eval_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    large_text_first_eval_seconds = "Some functions of nixpkgs, such as `importNpmLock`, copy a whole `package-lock.json` into the .drv file of a package. The evaluator has to hash and write this text for every new package before a build can start.";
    large_text_half_of_graph_known_seconds = "This is the case for a normal commit that changes half of the packages. A tool has to write only their .drv files, but it can find out which ones changed only after hashing all texts.";
    large_text_whole_graph_known_seconds = "This is the case for commits that change only documentation. The tools hash all texts again, but write no .drv files.";
    large_text_same_commit_seconds = "CI systems and developers often evaluate the same commit again. A tool with an evaluation cache can return the saved result.";
    small_text_first_eval_seconds = "The same new packages with little text. The difference to the first evaluation with large texts is the time that the texts cost.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = import ../../evaluator_cache_limits.nix ++ [
    "Most packages contain only a few KiB of text. A `package-lock.json` of a large web application often has 1 MiB or more."
    "All packages read the same generated `package-lock.json` and add their own first line, so the repository stays small, but every .drv file has a different text. A tool that notices the common part can save memory."
    "The packages use no nixpkgs code and have no dependencies. The test doesn't parse the text, unlike `importNpmLock`. The Lock File Parsing Speed Test measures parsing."
    "All tools write .drv files through the Nix daemon, which hashes and saves the text again. Tools with several processes can write several files at the same time."
    "Gradient is a server and also saves the packages in its database and the .drv files in its binary cache. Its time includes this work."
    "All packages of the first evaluation are new, but the Nix store already contains packages of earlier rounds. Every result is the median of 3 rounds. The machine is idle before each evaluation."
  ];
}
