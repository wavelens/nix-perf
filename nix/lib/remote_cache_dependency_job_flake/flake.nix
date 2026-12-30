# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      dependencyCounts = builtins.fromJSON (builtins.readFile ./dependency_counts.json);
      dependencyCount = dependencyCounts.${selected.repository_name};
      dependenciesPerVariable = 200;

      mkPackage =
        name: command: variables:
        derivation (
          {
            inherit name;
            inherit (selected) system;
            salt = selected.input;
            builder = "/bin/sh";
            args = [
              "-c"
              command
            ];
          }
          // variables
        );

      mkDependency =
        number:
        mkPackage "remote-cache-dependency-${toString number}"
          "[ -e /remote-cache-package-builds-allowed ] && echo $name $salt > $out"
          { };

      # Linux limits the length of one environment variable.
      dependencyVariables = builtins.listToAttrs (
        builtins.genList (group: {
          name = "dependencies${toString group}";
          value =
            let
              start = group * dependenciesPerVariable;
              remaining = dependencyCount - start;
            in
            builtins.genList (number: mkDependency (start + number)) (
              if remaining < dependenciesPerVariable then remaining else dependenciesPerVariable
            );
        }) ((dependencyCount + dependenciesPerVariable - 1) / dependenciesPerVariable)
      );
      variables = builtins.concatStringsSep " " (
        map (name: "$" + name) (builtins.attrNames dependencyVariables)
      );
    in
    {
      remoteCachePackages = builtins.concatLists (builtins.attrValues dependencyVariables);
      hydraJobs.package = mkPackage "package-with-remote-cache-dependencies" ''
        for dependency in ${variables}; do
          read -r content < $dependency || exit 1
        done
        echo $salt > $out
      '' dependencyVariables;
    };
}
