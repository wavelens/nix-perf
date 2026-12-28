# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

MISSING_PACKAGE_COUNT = 10000
EMPTY_WEB_SERVER_URL = "http://storage:8404"


def measure_cache_lookup_ms_per_missing_package(cache_url: str, list_number: int) -> float:
    lookup = ["nix-store", "--realise", "--dry-run", "--store", "/root/empty-store"]
    lookup += ["--option", "substituters", cache_url, "--option", "http-connections", "1"]
    start = time.monotonic()
    client.succeed(
        f"XDG_CACHE_HOME=$(mktemp --directory --tmpdir=/dev/shm) {shlex.join(lookup)} $(cat /root/missing-packages-{list_number})"
        " > /root/lookup-output 2>&1 || echo 'Nix failed.' >> /root/lookup-output"
    )
    milliseconds = (time.monotonic() - start) * 1000
    missing = int(client.succeed("grep --count -- -missing /root/lookup-output || true"))
    cache_ask_failure_line_count = int(
        client.succeed(
            "grep --count --extended-regexp 'disabling binary cache|unable to download|Nix failed' /root/lookup-output"
            " || true"
        )
    )
    if missing != MISSING_PACKAGE_COUNT or cache_ask_failure_line_count > 0:
        output = client.succeed("grep --invert-match -- -missing /root/lookup-output | tail --lines=20 || true")
        raise RuntimeError(f"Nix reported {missing} packages as missing. Its last messages: {output}")
    return milliseconds / MISSING_PACKAGE_COUNT


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    server.succeed(
        create_packages_command(int(server.succeed("cat /etc/uploaded-small-package-count")), selected_input)
        + f" && xargs --max-procs=8 --max-args=250 {get_upload_command()} < /root/package-paths > /dev/null"
    )
    client.succeed(
        f"head --bytes=20M /dev/zero | openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass pass:missing-{selected_input}"
        " | tr --delete --complement 0-9a-df-np-sv-z | fold --width=32"
        f" | sed --quiet '1,{2 * MISSING_PACKAGE_COUNT}s|.*|/nix/store/&-missing|p'"
        f" | split --lines={MISSING_PACKAGE_COUNT} --numeric-suffixes=1 --suffix-length=1 - /root/missing-packages-"
    )
    wait_for_postgres_statistics()
    for url in (get_binary_cache_url(), EMPTY_WEB_SERVER_URL):
        measure_cache_lookup_ms_per_missing_package(url, 1)


def measure(selected_input: str) -> None:
    for metric, url in (
        ("ms_per_missing_package", get_binary_cache_url()),
        ("ms_per_missing_package_empty_web_server", EMPTY_WEB_SERVER_URL),
    ):
        save_metric_value(metric, measure_cache_lookup_ms_per_missing_package(url, 2))


def check(selected_input: str) -> None:
    existing = server.succeed("shuf --head-count=100 /root/package-paths").split()
    client.succeed(shlex.join(["nix", "path-info", "--store", get_binary_cache_url(), *existing]))

