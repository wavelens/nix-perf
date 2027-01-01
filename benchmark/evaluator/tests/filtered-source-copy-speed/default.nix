# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  folderCount ? 200,
  filesPerFolder ? 100,
  ...
}:
let
  selectedFileCount = folderCount * filesPerFolder / 2;
in
{
  name = "Filtered Source Copy Speed Test";
  description = "Evaluate ${toString folderCount} packages that each select ${toString (filesPerFolder / 2)} files of a Git repository with `builtins.path` and a filter function. The results show how long the first evaluation and evaluations after small commits take.";
  steps = [
    ../../evaluator_test_steps.py
    ./filtered_source_steps.py
  ];
  flake = lib-perf.writeFilteredFolderSourcePackagesFlake {
    inherit pkgs folderCount filesPerFolder;
    selectedFilePrefix = "source-";
  };
  repositoryNames = [
    "filtered-sources"
    "no-sources"
  ];
  machines.client = lib.recursiveUpdate (import ../../evaluator_machine.nix) {
    configuration.environment.systemPackages = [ pkgs.openssl ];
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "repositories-and-inputs";
    metric = "first_eval_with_source_files_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    first_eval_with_source_files_seconds = "Packages in large repositories select only the files that they need. The first evaluation filters, hashes and copies all of these files into the Nix store.";
    first_eval_without_source_files_seconds = "Shows how long the first evaluation of the same repository takes if the packages have no source files. The first evaluation with source files can't be much faster.";
    changed_source_file_eval_seconds = "Developers and CI systems evaluate after every commit. This value shows whether a change of one file costs the work for the files of all packages again.";
    no_source_change_eval_seconds = "Many commits only change files that no package uses. A tool that remembers the filtered files doesn't need to read them again.";
    eval_without_source_files_seconds = "Shows how long a tool needs after a commit if the packages have no source files. The other results after a commit can't be much lower.";
    same_commit_eval_seconds = "CI systems evaluate the same commit again after a restart or for another branch. A tool with an evaluation cache returns the saved result.";
  };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 15;
  knownLimits = import ../../evaluator_cache_limits.nix ++ [
    "Every result is the time of a whole evaluation. The packages with source files select ${toString selectedFileCount} files in total."
    "Every measurement repeats all steps 3 times with new random files and takes the median. All files have 4 KiB. With larger files, the hash function needs a larger share of the time."
    "The filter starts in the root folder of the repository, like `lib.fileset`. It also runs for the names of the other folders, but not for their files. It uses only `builtins` and `lib.fileset` itself needs more time per file."
    "Some tools also copy the whole repository into the Nix store once. Both repositories have the same number of files. The Git Repository Copy Speed Test measures this copy."
    "Tools with several workers can copy the files of several packages at the same time."
  ];
}
