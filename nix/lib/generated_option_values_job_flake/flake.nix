# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      inherit (builtins.fromJSON (builtins.readFile ./module_option_group_counts.json))
        moduleCount
        optionsPerGroup
        optionGroupCountsByRepo
        ;
      config = import ./generated_module_configuration.nix {
        lib = import ./lib;
        inherit (selected) input;
        inherit moduleCount;
        groupCount = optionGroupCountsByRepo.${selected.repository_name};
      };
    in
    assert builtins.length (builtins.attrNames config.module-0.group-0) == optionsPerGroup;
    {
      hydraJobs.job = derivation {
        name = "option-values";
        inherit (selected) system;
        builder = "/bin/sh";
        values = builtins.hashString "sha256" (builtins.toJSON config);
      };
    };
}
