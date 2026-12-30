# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    { self }:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      packageCount = builtins.fromJSON (builtins.readFile ./package_count.json);
      isEven = number: builtins.bitAnd number 1 == 0;

      splitLines =
        text: builtins.filter (part: builtins.isString part && part != "") (builtins.split "\n" text);
      parseRequirementLine =
        line:
        builtins.concatStringsSep " " (
          builtins.match "([a-z0-9-]+)==([0-9.]+) --hash=sha256:([0-9a-f]+)" line
        );
      readRequirements =
        text:
        if selected.repository_name == "with-regex" then
          builtins.concatStringsSep "\n" (map parseRequirementLine (splitLines text))
        else if selected.repository_name == "split-only" then
          builtins.concatStringsSep "\n" (splitLines text)
        else
          text;

      mkJob =
        number:
        let
          name = "package-${toString number}";
        in
        {
          inherit name;
          value = derivation {
            inherit name;
            inherit (selected) system;
            version = "${
              if isEven number then selected.input else selected.shared_input
            } ${selected.repository_name}";
            requirementsHash = builtins.hashString "sha256" (
              readRequirements (builtins.readFile (./requirements + "/${toString number}.txt"))
            );
            builder = "/bin/sh";
            args = [
              "-c"
              "echo > $out"
            ];
          };
        };
    in
    {
      hydraJobs = builtins.listToAttrs (builtins.genList mkJob packageCount);
    };
}
