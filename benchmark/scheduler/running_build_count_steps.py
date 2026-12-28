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
    echo "$EPOCHREALTIME $running" >> {RUNNING_BUILDS_FILE}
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


def read_running_builds(builder: Any) -> list[tuple[float, int]]:
    lines = [line.split() for line in builder.succeed(f"cat {RUNNING_BUILDS_FILE}").splitlines()]
    return [(float(seconds), int(running)) for seconds, running in lines]


def sum_running_build_seconds(builder: Any, start: float = 0) -> float:
    changes = itertools.pairwise(read_running_builds(builder))
    return sum(running * max(0, end - max(change, start)) for (change, running), (end, _) in changes)


def count_running_builds() -> int:
    return sum(read_running_builds(builder)[-1][1] for builder in running_vms_for_machine_name("builder"))


def read_package_paths(repository_name: str) -> dict[str, str]:
    jobs = f"{REPOSITORIES_DIRECTORY}/{repository_name}#hydraJobs"
    output = client.succeed(f"nix eval --json {jobs} --apply 'builtins.mapAttrs (_: job: job.outPath)'")
    paths: dict[str, str] = json.loads(output)
    return paths
