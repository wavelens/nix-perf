# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    { self }:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      folder = ./. + "/${selected.repository_name}";
      readFileVersion = name: (import (folder + "/${name}") { callPackage = null; }).fileVersion;
      fileVersions =
        if selected.repository_name == "no-files" then
          [ ]
        else
          map readFileVersion (builtins.attrNames (builtins.readDir folder));
    in
    {
      hydraJobs.job = derivation {
        name = "job-with-imported-file-versions";
        inherit (selected) system;
        salt = selected.input;
        fileVersionsHash = builtins.hashString "sha256" (builtins.concatStringsSep "\n" fileVersions);
        builder = "/bin/sh";
        args = [
          "-c"
          "echo > $out"
        ];
      };
    };
}
