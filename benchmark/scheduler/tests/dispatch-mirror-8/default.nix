# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

arguments:
import ../dispatch-mirror (arguments // { packageCount = 8; })
// {
  name = "Dispatch Mirror Test (8 packages)";
  description = "Build the real dependency graph of the Linux kernel, Firefox, GHC, LLVM, GCC, Rust, Go and Node.js from the bootstrap tools up. Every package of the graph finishes immediately.";
  expectedMeasurementMinutes = 15;
}
