# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  packageCount ? 32,
  ...
}:
import ../../flake_evaluation_speed.nix {
  inherit lib;
  firstEvaluation = "This is the wait on a new machine or after an update of nixpkgs. The tool writes the .drv files of the packages and of all their dependencies.";
  partOfGraphKnown = "This is the usual wait after a change to your own packages. The .drv files of all dependencies already exist and only the ${toString packageCount} packages are new.";
  testLimits = [
    "The packages are the ones that the dispatch mirror test builds. Here nothing is built."
    "nixpkgs is a locked flake input that never changes. It is in the Nix store before the first evaluation."
    "Every commit sets the environment variable `NIX_PERF_SALT` in all packages to a new text. Their dependencies stay the same, even if a dependency is also in the list."
    "The packages share many dependencies. Tools with several worker processes evaluate shared parts more than once."
    "Gradient is a server. Its time includes the download of the small flake repository from a Git server on the same machine and the database."
  ];
}
// {
  name = "Real Package Evaluation Speed Test";
  description = "Evaluate ${toString packageCount} large packages from nixpkgs, for example Linux, Firefox, GHC and LLVM. The test repeats this after commits that change all of these packages or none.";
  topic = {
    id = "evaluating-nix-code";
    metric = "first_eval_seconds";
    includesEvaluation = true;
  };
  flake = lib-perf.writeRealPackageJobFlake { inherit pkgs packageCount; };
  repositoryNames = [
    "program-start"
    "real-packages"
  ];
  machines.client = import ../../evaluator_machine_with_nixpkgs_archive.nix { inherit pkgs lib; };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 10;
}
