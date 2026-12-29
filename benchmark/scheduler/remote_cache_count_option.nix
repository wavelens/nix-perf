# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ lib, ... }:
{
  options.simulatedRemoteCacheCount = lib.mkOption {
    type = lib.types.ints.between 1 5;
    default = 1;
    description = "Number of simulated remote binary caches that this machine asks for packages.";
  };
}
