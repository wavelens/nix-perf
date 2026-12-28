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
  description = "Evaluate ${toString folderCount} packages that each select ${toString (filesPerFolder / 2)} files of a Git repository with `builtins.path` and a filter function. The results show how long the first evaluation needs per file and how long evaluations take after small commits.";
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
  metrics = {
    first_eval_us_per_file_empty_store = {
      unit = "µs/file";
      relevanceDescription = "Packages in large repositories select only the files that they need. The first evaluation filters, hashes and copies all of these files into the Nix store.";
    };
  }
  // lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    changed_source_file_eval_seconds = "Developers and CI systems evaluate after every commit. This value shows whether a change of one file costs the work for the files of all packages again.";
    no_source_change_eval_seconds = "Many commits only change files that no package uses. A tool that remembers the filtered files doesn't need to read them again.";
    eval_without_source_files_seconds = "Shows how long a tool needs after a commit if the packages have no source files. The other results after a commit can't be much lower.";
    same_commit_eval_seconds = "CI systems evaluate the same commit again after a restart or for another branch. A tool with an evaluation cache returns the saved result.";
  };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 15;
  knownLimits = import ../../evaluator_cache_limits.nix ++ [
    "The time per file is the first evaluation minus the first evaluation of the same repository and the same packages without source files, divided by the ${toString selectedFileCount} selected files. All other results are the time of a whole evaluation."
    "Every measurement repeats all steps 3 times with new random files and takes the median. All files have 4 KiB. With larger files, the hash function needs a larger share of the time."
    "The filter starts in the root folder of the repository, like `lib.fileset`. It also runs for the names of the other folders, but not for their files. It uses only `builtins` and `lib.fileset` itself needs more time per file."
    "Every tool also copies the whole repository into the Nix store once. Both repositories have the same number of files, so this isn't part of the time per file. It is part of the time after a commit. The Git Repository Copy Speed Test measures it."
    "Tools with several workers can copy the files of several packages at the same time."
  ];
}
