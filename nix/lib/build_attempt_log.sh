# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

log_attempt() {
  attempt="$PWD/build-attempt,$pname,$1,$(date +%s.%N),$NIX_BUILD_CORES"
  mkdir "$attempt"
  ln -s "$PATH/true" "$attempt/true"
  "$attempt/true"
}
log_attempt start
