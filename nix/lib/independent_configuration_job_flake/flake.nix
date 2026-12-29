# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      inherit (builtins.fromJSON (builtins.readFile ./configuration_module_option_counts.json))
        configurationCount
        moduleCount
        groupCount
        ;
      lib = import ./lib;

      hashConfiguration =
        number:
        builtins.hashString "sha256" (
          builtins.toJSON (
            import ./generated_module_configuration.nix {
              inherit lib moduleCount groupCount;
              input = "${selected.input}-${toString number}";
            }
          )
        );
      numbers = builtins.genList (number: number) configurationCount;

      mkJob =
        name: configurations:
        derivation {
          inherit name configurations;
          inherit (selected) system;
          builder = "/bin/sh";
        };
    in
    {
      hydraJobs =
        if selected.repository_name == "all-configs-one-job" then
          { job = mkJob "all-configurations" (map hashConfiguration numbers); }
        else
          builtins.listToAttrs (
            map (number: rec {
              name = "configuration-${toString number}";
              value = mkJob name [ (hashConfiguration number) ];
            }) numbers
          );
    };
}
