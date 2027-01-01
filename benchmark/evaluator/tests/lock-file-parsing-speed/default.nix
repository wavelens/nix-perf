# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  lockFileCount ? 20,
  packagesPerLockFile ? 1000,
  ...
}:
{
  name = "Lock File Parsing Speed Test";
  description = "Evaluate a flake that reads ${toString lockFileCount} lock files with ${toString packagesPerLockFile} packages each. The files have the TOML format of `Cargo.lock`. The results show how long an evaluation takes after a commit that changes all lock files or only one, compared to the same evaluation without parsing.";
  steps = [
    ../../evaluator_test_steps.py
    ./lock_file_version_steps.py
  ];
  flake = lib-perf.writeLockFileJobFlakeRepo { inherit pkgs lockFileCount packagesPerLockFile; };
  repositoryNames = [
    "unparsed-lock-files"
    "parsed-lock-files"
  ];
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "evaluating-nix-code";
    metric = "parsed_lock_files_all_changed_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    parsed_lock_files_all_changed_seconds = "Nix packages for Rust and Python programs often read `Cargo.lock` or `uv.lock` during the evaluation. A repository with many such projects waits for this in every evaluation.";
    parsed_lock_files_one_changed_seconds = "Developers and CI systems evaluate after every commit. This value shows whether a change of one lock file costs the work for all others again.";
    unparsed_lock_files_all_changed_seconds = "Shows how long the same evaluation takes if it reads the files but doesn't parse them. The other results after a change of all files can't be much lower.";
    unparsed_lock_files_one_changed_seconds = "Shows how long the same evaluation takes without parsing after a change of one file. The other results after such a commit can't be much lower.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 10;
  knownLimits = import ../../evaluator_one_job_limits.nix ++ [
    "Every result is the time of a whole evaluation. Subtract the result without parsing to get the time for the parsing."
    "Both repositories contain the same files. One flake parses them with `builtins.fromTOML`, the other one only reads the text."
    "`nix` and `iets` read the files directly from the Git repository. The other tools first copy the whole repository into the Nix store. The results without parsing include this copy."
    "The packages have generated names, versions and checksums. A file has about 295 KB. For comparison, the `Cargo.lock` of the Gradient server has 221 KB for 814 packages."
    "The flake uses the name, version and checksum of every package, but creates no download for each package. The Derivation Graph Write Speed Test measures how fast a tool creates many derivations."
    "Every measurement repeats all steps 3 times and takes the median. A changed file gets a new version of the project and all its other packages stay the same."
    "The flake has a single job, so the test has no evaluations with partly known .drv files. The Derivation Graph Write Speed Test measures them. Evaluations of the same commit are part of the Filtered Source Copy Speed Test."
    "Gradient also compresses the repository and saves it in its binary cache. The results without parsing include this time."
  ];
}
