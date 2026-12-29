# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ mkShellDerivation, ... }:
{
  hydraJobs = {
    broken-job = throw "This job is broken.";
    job = mkShellDerivation "echo works > $out" { };
  };
}
