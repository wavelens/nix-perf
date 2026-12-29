# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    { self }:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      packageCount = builtins.fromJSON (builtins.readFile ./package_count.json);
      lockFile = builtins.readFile (./. + "/${selected.repository_name}.json");
      isEven = number: builtins.bitAnd number 1 == 0;

      mkPackage =
        number:
        let
          name = "package-${toString number}";
          version = if isEven number then selected.input else selected.shared_input;
        in
        {
          inherit name;
          value = derivation {
            inherit name;
            inherit (selected) system;
            packageLock = "${name} ${version}\n${lockFile}";
            passAsFile = [ "packageLock" ];
            builder = "/bin/sh";
            args = [
              "-c"
              "echo > $out"
            ];
          };
        };
    in
    {
      hydraJobs = builtins.listToAttrs (builtins.genList mkPackage packageCount);
    };
}
