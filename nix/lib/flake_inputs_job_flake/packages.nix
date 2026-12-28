# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

inputs:
let
  selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
  inputCount = builtins.fromJSON (builtins.readFile ./flake_lock_input_count.json);

  usedInputs = {
    no-inputs = [ ];
    unused-inputs = [ ];
    used-inputs = builtins.genList (index: inputs."input-${toString index}") inputCount;
  };
in
{
  hydraJobs.job = derivation {
    name = "job";
    inherit (selected) system;
    salt = selected.input;
    fileHashes = map (
      input: builtins.hashString "sha256" (builtins.readFile "${input}/file-0")
    ) usedInputs.${selected.repository_name};
    builder = "/bin/sh";
    args = [
      "-c"
      "echo > $out"
    ];
  };
}
