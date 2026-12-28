# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

# Splits the alphabetical list of pkgs/by-name into equal parts and takes the
# first package of each part that evaluates without an error. If no package of
# a part evaluates, the search continues in the next part.
{ pkgs, count }:
let
  inherit (pkgs) lib;
  packages = import pkgs.path {
    inherit (pkgs.stdenv.hostPlatform) system;
    config = { };
    overlays = [ ];
  };
  packagesByName = pkgs.path + "/pkgs/by-name";
  listFolders =
    path: lib.attrNames (lib.filterAttrs (_: type: type == "directory") (builtins.readDir path));
  allNames = lib.concatMap (prefix: listFolders (packagesByName + "/${prefix}")) (
    listFolders packagesByName
  );
  partStart = part: part * lib.length allNames / count;
  evaluates =
    name:
    (builtins.tryEval (lib.isDerivation packages.${name} && packages.${name}.drvPath != "")).value;
  firstEvaluatingIndex =
    index:
    if index >= lib.length allNames then
      throw "pkgs/by-name has too few packages for ${toString count} jobs"
    else if evaluates (lib.elemAt allNames index) then
      index
    else
      firstEvaluatingIndex (index + 1);
  addNextIndex =
    indexes: part:
    indexes
    ++ [ (firstEvaluatingIndex (lib.max (partStart part) (lib.last ([ (-1) ] ++ indexes) + 1))) ];
in
map (lib.elemAt allNames) (lib.foldl' addNextIndex [ ] (lib.range 0 (count - 1)))
