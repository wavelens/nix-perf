# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ mkShellDerivation, self, ... }:
mkShellDerivation "echo works > $out" { commitCount = self.revCount; }
