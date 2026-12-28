# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
MAX_SECONDS_PER_DEPENDENCY = 2


def read_dependency_counts() -> dict[str, int]:
    counts: dict[str, int] = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/dependency_counts.json")
    )
    return counts


def build_signed_dependencies(repository_name: str) -> None:
    packages = shlex.quote(f'(builtins.getFlake "{FLAKE_URLS[repository_name]}").remoteCachePackages')
    cache = "file:///srv/remote-cache?compression=zstd&secret-key=/etc/remote-cache-signing-key"
    client.succeed(
        f"nix build --refresh --impure --no-link --print-out-paths --option substitute false --expr {packages} > /tmp/packages",
        f"nix copy --to {shlex.quote(cache)} --stdin < /tmp/packages",
    )


def count_remote_cache_requests() -> int:
    return int(client.succeed("wc --lines < /var/log/nginx/access.log"))


def commit_and_build_package(repository_name: str) -> tuple[float, int]:
    commit_new_input(repository_name, ["input"])
    build_signed_dependencies(repository_name)
    sync_and_wait_for_vms_idle(machines_qemu)
    timeout_seconds = read_dependency_counts()[repository_name] * MAX_SECONDS_PER_DEPENDENCY
    requests = count_remote_cache_requests()
    start = time.monotonic()
    evaluate_and_build_flake(repository_name, timeout_seconds)
    elapsed_seconds = time.monotonic() - start
    sync_and_wait_for_vms_idle(machines_qemu)
    return elapsed_seconds, count_remote_cache_requests() - requests


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    for name in REPOSITORY_NAMES:
        commit_and_build_package(name)


def measure(selected_input: str) -> None:
    counts = read_dependency_counts()
    rounds: dict[str, list[tuple[float, int]]] = {name: [] for name in REPOSITORY_NAMES}
    for round_number in range(ROUND_COUNT):
        for name in REPOSITORY_NAMES if round_number % 2 == 0 else reversed(REPOSITORY_NAMES):
            rounds[name].append(commit_and_build_package(name))

    print(f"Seconds and requests per commit: {rounds}")
    additional_dependencies = counts["many-dependencies"] - counts["few-dependencies"]
    additional_seconds, additional_requests = (
        statistics.median(values["many-dependencies"]) - statistics.median(values["few-dependencies"])
        for values in ({name: [result[index] for result in rounds[name]] for name in REPOSITORY_NAMES} for index in (0, 1))
    )
    save_metric_value(
        "additional_ms_per_remote_cache_dependency", additional_seconds * 1000 / additional_dependencies
    )
    save_metric_value("remote_cache_requests_per_dependency", additional_requests / additional_dependencies)


def check(selected_input: str) -> None:
    expected = sum(read_dependency_counts().values()) * (1 + ROUND_COUNT)
    found = int(builder.succeed("nix path-info --all | grep --count -- '-remote-cache-dependency-[0-9]*$'"))
    assert found == expected, f"The builder has {found} dependencies from the cache instead of {expected}."
