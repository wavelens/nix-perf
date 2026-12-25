# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

arguments:
import ../dispatch-speed-chain (arguments // { packageCount = 300; })
// {
  name = "Dispatch Speed Chain Test (300 packages)";
  description = "Build 300 packages that finish immediately, each with a dependency on the previous package.";
  timeoutSeconds = 900;
  expectedMeasurementMinutes = 3;
}
