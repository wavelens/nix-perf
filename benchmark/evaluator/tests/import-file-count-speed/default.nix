# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  packageCount ? 24576,
  largeFileCount ? 8,
  ...
}:
{
  name = "Import File Count Speed Test";
  description = "Import the Nix code of ${toString packageCount} generated packages, once from ${toString largeFileCount} large files and once from one small file per package. The results show how long an evaluation takes after a commit that changes all files or only one file.";
  steps = [
    ../../evaluator_test_steps.py
    ./version_edit_steps.py
  ];
  flake = lib-perf.writeManyGeneratedFilesJobFlakeRepo {
    inherit pkgs packageCount;
    fileCounts = {
      large-files = largeFileCount;
      small-files = packageCount;
    };
  };
  repositoryNames = [
    "no-files"
    "large-files"
    "small-files"
  ];
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "evaluating-nix-code";
    metric = "small_files_import_all_changed_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    large_files_import_all_changed_seconds = "The package sets for Haskell and Perl in nixpkgs keep thousands of packages in one file. An evaluator has to read the whole file even if a job needs only one package.";
    large_files_import_one_changed_seconds = "Most commits change only a few files. A tool that remembers the content of unchanged files needs less time here than after a change of all files.";
    no_files_import_all_changed_seconds = "Shows how long the same evaluation takes without any import. Some tools also copy the whole repository into the Nix store in this time. The other results after a change of all files can't be much lower.";
    no_files_import_one_changed_seconds = "Shows how long the same evaluation takes without any import after a change of one file. The other results after such a commit can't be much lower.";
    small_files_import_all_changed_seconds = "nixpkgs has one small file per package in `pkgs/by-name`, more than 22,000 in total. This value shows how long an evaluator needs to open and read that many files.";
    small_files_import_one_changed_seconds = "Developers and CI systems evaluate after every commit. This value shows whether a change of one small file costs the work for all other files again.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = import ../../evaluator_one_job_limits.nix ++ [
    "Every result is the time of a whole evaluation. Subtract the result without imports to get the time for the imports."
    "All three repositories contain the large and the small files. They differ only in the files that the flake imports."
    "`nix` and `iets` read the files directly from the Git repository. The other tools first copy the whole repository into the Nix store. The results without imports include this copy."
    "Both folders have the same generated packages. A large file has about 5 MiB. A small file has about 1.6 KiB, like the average package file in `pkgs/by-name` of nixpkgs. All files are directly in their folder, while `pkgs/by-name` has one folder per package."
    "The flake reads only one text from each file. It doesn't evaluate the packages, so the test measures reading and parsing of Nix code and not the evaluation of packages."
    "Every measurement repeats all steps 3 times and takes the median. A changed file gets a new text in one line and the rest stays the same."
    "Small differences between a commit that changes all files and one that changes a single file have no meaning. In trials on a busy machine, `nix-eval-jobs` used between 7% less and 15% more CPU time after a change of one file, although it reads all files again in both cases."
    "The flake has a single job, so the test has no evaluations with partly known .drv files. The Derivation Graph Write Speed Test measures them. Evaluations of the same commit are part of the Filtered Source Copy Speed Test."
    "Gradient also compresses the repository and saves it in its binary cache. The results without imports include this time."
  ];
}
