# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      inherit (builtins.fromJSON (builtins.readFile ./graph_size.json))
        jobCount
        sharedLayerCount
        additionsPerDerivation
        ;
      sharedLayerBreadth = jobCount / sharedLayerCount;

      mkPackage =
        name: input: dependencies:
        derivation {
          inherit name;
          inherit (selected) system;
          salt = input;
          sum = builtins.foldl' (sum: number: sum + number) (builtins.stringLength name) (
            builtins.genList (number: number) additionsPerDerivation
          );
          builder = "/bin/sh";
          args = [
            "-c"
            "echo ${toString dependencies} > $out"
          ];
        };

      mkLayer =
        layerBelow: layer:
        builtins.genList (
          column:
          mkPackage "shared-${toString layer}-${toString column}" selected.shared_input (
            if layerBelow == [ ] then [ ] else [ (builtins.elemAt layerBelow column) ]
          )
        ) sharedLayerBreadth;
      topLayer = builtins.foldl' mkLayer [ ] (builtins.genList (layer: layer) sharedLayerCount);

      getDependency =
        {
          separate-dependencies = job: mkPackage "separate-${toString job}" selected.shared_input [ ];
          shared-dependencies =
            job: builtins.elemAt topLayer (job - job / sharedLayerBreadth * sharedLayerBreadth);
        }
        .${selected.repository_name};
    in
    {
      hydraJobs = builtins.listToAttrs (
        builtins.genList (job: {
          name = "job-${toString job}";
          value = mkPackage "job-${toString job}" selected.input [ (getDependency job) ];
        }) jobCount
      );
    };
}
