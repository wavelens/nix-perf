# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

EMPTY_STORE_DIR = "/root/empty-store"
READ_SENT_BYTES_COMMAND = "cat /sys/class/net/eth1/statistics/tx_bytes"
UPLOAD_TIMEOUT_SECONDS = 300
DOWNLOAD_TIMEOUT_SECONDS = 600
EMPTY_BODY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def get_cache_url_and_sign_options() -> tuple[str, str, str]:
    url = urlsplit(get_binary_cache_url())
    if url.scheme != "s3":
        return url.geturl(), "", ""
    storage_options = parse_qs(url.query)
    sign = f"--aws-sigv4 aws:amz:{storage_options['region'][0]}:s3"
    login = '"$AWS_ACCESS_KEY_ID:$AWS_SECRET_ACCESS_KEY"'
    curl_options = f"{sign} --user {login}"
    oha_options = f"{sign} -a {login} -H 'x-amz-content-sha256: {EMPTY_BODY_SHA256}'"
    return f"{storage_options['endpoint'][0]}/{url.netloc}", curl_options, oha_options


def create_packages_command(package_count: int, password: str) -> str:
    return (
        "mkdir /root/packages && cd /root/packages"
        f" && head --bytes={package_count * 2250} /dev/zero"
        f" | openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass pass:{password}"
        " | base64 --wrap=0 | split --bytes=3000 --numeric-suffixes --suffix-length=6 - package-"
        " && find . -type f | xargs --max-args=1000 nix-store --add > /root/package-paths"
    )


def create_random_package(password: str, size_bytes: int) -> str:
    return client.succeed(
        f"head --bytes={size_bytes} /dev/zero"
        f" | openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass pass:{password} > /root/random-package"
        " && nix-store --add /root/random-package"
    ).strip()


def create_large_package(vm: Any, password: str, size_bytes: int) -> None:
    list_packages = "nix-store --query --requisites $(realpath /etc/package-links/*) | sort"
    list_files = "xargs -I% sh -c 'find % -type f -print0 | sort --zero-terminated'"
    random_bytes = f"openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass pass:{password} < /dev/zero"
    vm.succeed(
        f"({list_packages} | shuf --random-source=<({random_bytes}) | {list_files} | xargs --null cat || true)"
        f" 2> /dev/null | head --bytes={size_bytes} > /root/large-package",
        f"test $(stat --format=%s /root/large-package) -eq {size_bytes}",
        "nix-store --add /root/large-package > /root/large-package-path",
    )


def run_command_on_all_clients(command: str) -> list[str]:
    clients = running_vms_for_machine_name("client")
    remaining_time = dt.timedelta(seconds=signal.getitimer(signal.ITIMER_REAL)[0]) or None
    with ThreadPoolExecutor(len(clients)) as threads:
        return list(threads.map(lambda vm: vm.succeed(command, timeout=remaining_time), clients))


def create_text_packages_command(
    salt: str, level_count: int, packages_per_level: int, package_sizes_kib: tuple[int, ...]
) -> str:
    return (
        f"nix-instantiate --eval --raw --read-write-mode --argstr salt \"{salt}\""
        f" --arg levelCount {level_count} --arg packagesPerLevel {packages_per_level}"
        f" --arg packageSizesKib \"[ {' '.join(map(str, package_sizes_kib))} ]\""
        " /etc/random-text-dependency-packages.nix"
    )


def upload_paths_from_command(upload_command: str, print_paths: str, packages_per_command: int) -> float:
    upload = f"XDG_CACHE_HOME=$(mktemp --directory) {upload_command} \"$@\""
    upload_all = f"xargs --max-args={packages_per_command} sh -c {shlex.quote(upload)} upload > /root/upload.log 2>&1"
    start = time.monotonic()
    client.succeed(f"{print_paths} | {upload_all}")
    return (time.monotonic() - start) * 1000


def restart_cache_and_clear_file_caches() -> None:
    # systemd refuses to start a service again after several restarts within a short time.
    for machine in (server, storage):
        machine.succeed("systemctl reset-failed")
    storage.succeed("systemctl restart garage.service")
    storage.wait_for_open_port(3900)
    restart_cache_and_database()
    wait_until_cache_accepts_uploads()
    for machine in (server, storage):
        machine.succeed("sync && echo 3 > /proc/sys/vm/drop_caches")


def count_cached_packages(package: str) -> int:
    list_packages = shlex.join(["nix", "path-info", "--recursive", "--store", get_binary_cache_url(), package])
    return int(client.succeed(f"XDG_CACHE_HOME=$(mktemp --directory) {list_packages} | wc --lines"))


def create_download_command(*store_paths: str) -> str:
    download = ["nix-store", "--realise", *store_paths, "--store", EMPTY_STORE_DIR]
    download += ["--option", "substituters", get_binary_cache_url()]
    download += ["--option", "trusted-public-keys", nix_signing_public_key()]
    return f"XDG_CACHE_HOME=$(mktemp --directory --tmpdir=/dev/shm) {shlex.join(download)}"


def measure_download_seconds(download_command: str) -> float:
    start = time.monotonic()
    run_client_command_with_timeout(download_command, DOWNLOAD_TIMEOUT_SECONDS)
    seconds = time.monotonic() - start
    print(f"{seconds:.2f} seconds, messages of Nix: {client.succeed('sed /^copying/d /tmp/tool-errors')}")
    return seconds


def replace_empty_store_with_tmpfs() -> None:
    run_command_on_all_clients(
        f"mkdir --parents {EMPTY_STORE_DIR}\n"
        f"if mountpoint --quiet {EMPTY_STORE_DIR}; then umount {EMPTY_STORE_DIR}; fi\n"
        f"mount --types tmpfs tmpfs {EMPTY_STORE_DIR}"
    )


def read_client_sent_bytes() -> int:
    return int(client.succeed(READ_SENT_BYTES_COMMAND))


def read_client_received_bytes() -> int:
    return int(client.succeed("cat /sys/class/net/eth1/statistics/rx_bytes"))


def wait_for_postgres_statistics() -> None:
    # PostgreSQL looks for tables without statistics once a minute. Its queries are slower until then.
    time.sleep(90)
