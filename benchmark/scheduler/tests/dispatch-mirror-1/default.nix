# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

arguments:
import ../dispatch-mirror (arguments // { packageCount = 1; })
// {
  name = "Dispatch Mirror Test (1 package)";
  description = "Build the real dependency graph of the Linux kernel from the bootstrap tools up. Every package of the graph finishes immediately.";
  expectedMeasurementMinutes = 5;
}
