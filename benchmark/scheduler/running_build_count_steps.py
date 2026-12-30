# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import itertools

RUNNING_BUILDS_FILE = "/run/running-builds"
RECORD_RUNNING_BUILDS_SCRIPT = f"""
exec {{empty_input}}<> <(:)
previous=
while ! read -r -t 0.02 -u $empty_input; do
  running=$(pgrep --full --count '^sleep [0-9]+$')
  if [ "$running" != "$previous" ]; then
    echo "$running" >> {RUNNING_BUILDS_FILE}
    previous=$running
  fi
done
"""


def start_recording_running_builds() -> None:
    for builder in running_vms_for_machine_name("builder"):
        start_background_script(builder, "record-running-builds", RECORD_RUNNING_BUILDS_SCRIPT, RUNNING_BUILDS_FILE)


def repository_names_by_round() -> list[list[str]]:
    rounds = itertools.groupby(sorted(REPOSITORY_NAMES), key=lambda name: name.rsplit("-", 1)[0])
    return [list(names) for _, names in rounds]


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    start_recording_running_builds()
    sync_and_wait_for_vms_idle([server])


def count_running_builds() -> int:
    builders = running_vms_for_machine_name("builder")
    return sum(int(builder.succeed(f"tail --lines=1 {RUNNING_BUILDS_FILE}")) for builder in builders)
