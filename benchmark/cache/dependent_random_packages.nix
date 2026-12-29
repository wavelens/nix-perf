# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ salt, groupCount }:
let
  layerCount = 9;
  packagesPerLayer = 11;

  mkPackage =
    group: layer: index: dependencies:
    let
      name = "package-${toString group}-${toString layer}-${toString index}";
      randomLines = builtins.genList (
        line: builtins.hashString "sha512" "${salt}-${name}-${toString line}"
      ) 23;
    in
    builtins.toFile name (builtins.concatStringsSep "\n" (dependencies ++ randomLines));

  mkLayer =
    group: layerBelow: layer:
    builtins.genList (
      index:
      mkPackage group layer index (
        if layerBelow == [ ] then
          [ ]
        else
          [
            (builtins.elemAt layerBelow index)
            (builtins.elemAt layerBelow (if index + 1 == packagesPerLayer then 0 else index + 1))
          ]
      )
    ) packagesPerLayer;

  mkGroup =
    group:
    mkPackage group layerCount 0 (
      builtins.foldl' (mkLayer group) [ ] (builtins.genList (layer: layer) layerCount)
    );
in
builtins.genList mkGroup groupCount
