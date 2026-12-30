# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 3
UNREACHABLE_CACHE_PORT = 8445
[REPOSITORY_NAME] = REPOSITORY_NAMES


@contextmanager
def drop_packets_to_cache_port() -> Generator[None]:
    rule = f"INPUT --protocol tcp --dport {UNREACHABLE_CACHE_PORT} --jump DROP"
    client.succeed("systemctl restart nginx.service", f"iptables --insert {rule}")
    try:
        yield
        count_packets = "iptables --list INPUT 1 --verbose --numeric --exact | awk '{ print $1 }'"
        dropped_packets = int(client.succeed(count_packets))
        print(f"Dropped packets to the unreachable cache: {dropped_packets}")
        assert dropped_packets, "The tool never asked the unreachable cache."
    finally:
        client.succeed(f"iptables --delete {rule}")


def time_remote_cache_commit_build() -> float:
    commit_new_input(REPOSITORY_NAME, ["input"])
    build_signed_dependencies(REPOSITORY_NAME)
    sync_and_wait_for_vms_idle(machines_qemu)
    start = time.monotonic()
    evaluate_and_build_flake(REPOSITORY_NAME, TIMEOUT_SECONDS)
    return time.monotonic() - start


def count_cache_requests(port: int) -> int:
    count_lines = f"awk '/^{port} .*narinfo/ {{ count++ }} END {{ print count + 0 }}'"
    return int(client.succeed(f"{count_lines} /var/log/nginx/access.log"))


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    time_remote_cache_commit_build()
    requests = count_cache_requests(443)
    assert requests >= DEPENDENCY_COUNT, (
        f"The tool asked the cache only {requests} times for {DEPENDENCY_COUNT} dependencies."
    )


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {
        "build_commit_both_caches_seconds": [],
        "build_first_commit_offline_cache_seconds": [],
        "build_second_commit_offline_cache_seconds": [],
    }
    for _ in range(ROUND_COUNT):
        time.sleep(SECONDS_BETWEEN_OUTAGES)
        time_remote_cache_commit_build()
        earlier_requests = count_cache_requests(UNREACHABLE_CACHE_PORT)
        seconds["build_commit_both_caches_seconds"].append(time_remote_cache_commit_build())
        assert count_cache_requests(UNREACHABLE_CACHE_PORT) > earlier_requests, (
            "The tool didn't ask the second cache while both caches were online."
        )
        with drop_packets_to_cache_port():
            for position in ("first", "second"):
                try:
                    commit_seconds = time_remote_cache_commit_build()
                except ToolFailure as failure:
                    raise ToolFailure(
                        f"The {position} commit wasn't built while one binary cache was offline: {failure}"
                    ) from failure
                seconds[f"build_{position}_commit_offline_cache_seconds"].append(commit_seconds)
    print(f"Seconds per commit: {seconds}")
    for metric, values in seconds.items():
        save_metric_value(metric, statistics.median(values))


def check(selected_input: str) -> None:
    pass
