# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  salt,
  packageCount,
  packageSizeKib,
  dependencies,
}:
let
  dependencyPaths = map builtins.storePath dependencies;
  mkRandomLines =
    number:
    builtins.genList (
      line: builtins.hashString "sha512" "${salt}-${toString number}-${toString (line / 2)}"
    ) (packageSizeKib * 8);
in
builtins.concatStringsSep "\n" (
  builtins.genList (
    number:
    builtins.toFile "new-package-${toString number}" (
      builtins.concatStringsSep "\n" (dependencyPaths ++ mkRandomLines number)
    )
  ) packageCount
)
