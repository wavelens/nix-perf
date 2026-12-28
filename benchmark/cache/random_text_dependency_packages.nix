# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  salt,
  levelCount,
  packagesPerLevel,
  packageSizesKib,
}:
let
  mkPackage =
    name: textBytes: dependencies:
    let
      randomLines = builtins.genList (
        line: builtins.hashString "sha512" "${salt}-${name}-${toString (line / 2)}"
      ) (textBytes / 128);
    in
    builtins.toFile name (builtins.concatStringsSep "\n" (dependencies ++ randomLines));

  mkLevel =
    levelBelow: level:
    builtins.genList (
      index:
      let
        sizeCount = builtins.length packageSizesKib;
        kibibytes = builtins.elemAt packageSizesKib (index - index / sizeCount * sizeCount);
      in
      mkPackage "package-${toString level}-${toString index}" (kibibytes * 1024) levelBelow
    ) packagesPerLevel;
in
mkPackage "root" 1024 (builtins.foldl' mkLevel [ ] (builtins.genList (level: level) levelCount))
