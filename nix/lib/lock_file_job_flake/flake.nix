# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    { self }:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      describePackage = package: "${package.name} ${package.version} ${package.checksum or ""}";
      describePackages = lockFile: builtins.concatStringsSep "\n" (map describePackage lockFile.package);
      readPackages =
        text:
        if selected.repository_name == "parsed-lock-files" then
          describePackages (builtins.fromTOML text)
        else
          text;
      hashLockFile =
        name: builtins.hashString "sha256" (readPackages (builtins.readFile (./lock-files + "/${name}")));
    in
    {
      hydraJobs.job = derivation {
        name = "job-with-locked-packages";
        inherit (selected) system;
        salt = selected.input;
        lockFileHashes = map hashLockFile (builtins.attrNames (builtins.readDir ./lock-files));
        builder = "/bin/sh";
        args = [
          "-c"
          "echo > $out"
        ];
      };
    };
}
