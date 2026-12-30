# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    { self }:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      counts = builtins.fromJSON (builtins.readFile ./package_counts.json);
      dependencyCount = builtins.fromJSON (builtins.readFile (./. + "/${selected.repository_name}.json"));
      isEven = number: builtins.bitAnd number 1 == 0;

      mkPackage =
        name: version: attributes:
        derivation (
          {
            inherit name;
            version = "${version} ${selected.repository_name}";
            inherit (selected) system;
            builder = "/bin/sh";
            args = [
              "-c"
              "echo > $out"
            ];
          }
          // attributes
        );

      mkPathList = storePaths: {
        storePaths = builtins.concatStringsSep "\n" storePaths;
        passAsFile = [ "storePaths" ];
      };

      otherDependencies = builtins.genList (
        number: mkPackage "dependency-${toString (number + 1)}" selected.shared_input { }
      ) (counts.dependencies - 1);
      firstDependency = mkPackage "dependency-0" selected.shared_input (
        mkPathList (map (dependency: "${dependency}") otherDependencies)
      );
      dependencies = [ firstDependency ] ++ otherDependencies;

      printStorePath =
        number:
        let
          storePath = "${builtins.elemAt dependencies number}";
        in
        if number < dependencyCount then storePath else builtins.unsafeDiscardStringContext storePath;

      mkJob =
        number:
        let
          name = "package-${toString number}";
        in
        {
          inherit name;
          value = mkPackage name (if isEven number then selected.input else selected.shared_input) (
            mkPathList (builtins.genList printStorePath counts.dependencies)
          );
        };
    in
    {
      hydraJobs = builtins.listToAttrs (builtins.genList mkJob counts.packages);
    };
}
