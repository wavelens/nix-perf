# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);

      build =
        name: script:
        derivation {
          inherit name;
          inherit (selected) system;
          builder = "/bin/sh";
          args = [
            "-c"
            script
          ];
        };

      first = build "first" "echo ${selected.input} > $out";
    in
    {
      hydraJobs = {
        inherit first;
        second = build "second" "read -r line < ${first}; echo $line second > $out";
      };
    };
}
