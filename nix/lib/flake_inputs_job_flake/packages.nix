# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

inputs:
let
  selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
  usedInputs =
    if selected.repository_name == "unused-inputs" then
      [ ]
    else
      builtins.attrValues (removeAttrs inputs [ "self" ]);
in
{
  hydraJobs.job = derivation {
    name = "job";
    inherit (selected) system;
    salt = selected.input;
    fileHashes = map (
      input: builtins.hashString "sha256" (builtins.readFile "${input}/file-0")
    ) usedInputs;
    builder = "/bin/sh";
    args = [
      "-c"
      "echo > $out"
    ];
  };
}
