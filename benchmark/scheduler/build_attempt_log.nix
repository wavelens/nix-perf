# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  nix.settings.extra-sandbox-paths = [ "/build-attempts" ];
  systemd.tmpfiles.rules = [
    "d /build-attempts 0777 root root"
    "f /build-attempts/log 0666 root root"
  ];
}
