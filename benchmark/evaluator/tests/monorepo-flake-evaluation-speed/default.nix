# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  jobCount ? 1000,
  ...
}:
import ../../flake_evaluation_speed.nix {
  inherit lib;
  firstEvaluation = "A new CI machine or a new developer starts with an empty Nix store. The tool loads the repository, evaluates every package and writes all .drv files.";
  partOfGraphKnown = "This is the usual wait after a commit in a monorepo. The commit changes the library `glib` and all packages that depend on it. The .drv files of the other packages already exist.";
  testLimits = [
    "The jobs are spread evenly over the alphabetical list of the packages in `pkgs/by-name`. Packages with an evaluation error, for example because of an unfree license, are replaced by the next package."
    "A change to `glib` affects about a third of the jobs. Changes to other packages can affect a single job or all of them."
    "The result includes loading, evaluation and writing of the .drv files. The Git Repository Copy Speed Test and the Derivation Graph Write Speed Test measure two of these parts alone."
    "Gradient is a server and fetches every commit from a Git server on the same machine. Its time includes the upload of the repository to its own binary cache and the database. The other tools read the repository from the disk."
    "The repository has only a few commits. A long history can make the download slower."
  ];
}
// {
  name = "Monorepo Flake Evaluation Speed Test";
  description = "Load a flake from a Git repository with all files of nixpkgs and evaluate ${toString jobCount} of its packages. The test repeats this after commits that change some packages or none.";
  topic = {
    id = "repositories-and-inputs";
    metric = "first_eval_seconds";
    includesEvaluation = true;
  };
  flake = lib-perf.writeNixpkgsMonorepo { inherit pkgs jobCount; };
  repositoryNames = [
    "program-start"
    "monorepo"
  ];
  machines.client = import ../../evaluator_machine.nix;
  timeoutSeconds = 14400;
  expectedMeasurementMinutes = 20;
}
