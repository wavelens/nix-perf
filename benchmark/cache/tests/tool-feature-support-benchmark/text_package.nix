# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ salt, contentAddressed }:
derivation (
  {
    name = "text-package";
    system = builtins.currentSystem;
    builder = "/bin/sh";
    args = [
      "-c"
      "echo log of ${salt}; echo ${salt} > $out"
    ];
  }
  // (
    if contentAddressed then
      {
        __contentAddressed = true;
        outputHashMode = "recursive";
        outputHashAlgo = "sha256";
      }
    else
      { }
  )
)
