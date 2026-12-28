# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 3
PACKAGES_PER_ROUND = 16
PACKAGE_BYTES = 256 * 2**20


def package_paths_file(round_number: int) -> str:
    return f"/root/packages-of-round-{round_number}"


@contextmanager
def limit_client_bandwidth() -> Generator[None]:
    client.succeed("tc qdisc add dev eth1 root tbf rate 1gbit burst 1mb limit 4mb")
    yield
    client.succeed("tc qdisc delete dev eth1 root")


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    for round_number in range(ROUND_COUNT):
        for package in range(PACKAGES_PER_ROUND):
            password = f"{selected_input}-{round_number}-{package}"
            client.succeed(
                f"head --bytes={PACKAGE_BYTES} /dev/zero"
                f" | openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass pass:{password} > /root/random-package",
                f"nix-store --add /root/random-package >> {package_paths_file(round_number)}",
            )
        client.succeed(f"echo {selected_input}-{round_number} > /root/small-package-{round_number}")


def upload_all_packages_at_once(round_number: int) -> None:
    upload = f'date +%s.%N >> /root/starts && XDG_CACHE_HOME=$(mktemp --directory) {get_upload_command()} "$1" && date +%s.%N >> /root/ends'
    client.succeed("rm --force /root/starts /root/ends")
    status, output = client.execute(
        f"xargs --max-procs={PACKAGES_PER_ROUND} --max-args=1 sh -c {shlex.quote(upload)} upload"
        f" < {package_paths_file(round_number)} 2>&1"
    )
    if status != 0:
        finished = len(client.succeed("touch /root/ends && cat /root/ends").split())
        different_lines = "\n".join(dict.fromkeys(output.splitlines()))
        raise ToolFailure(f"{different_lines}\n{finished} of {PACKAGES_PER_ROUND} uploads finished.")
    starts, ends = ([float(line) for line in client.succeed(f"cat /root/{name}").split()] for name in ("starts", "ends"))
    print(f"The uploads took {max(ends) - min(starts)} seconds.")
    assert len(ends) == PACKAGES_PER_ROUND and max(starts) < min(ends), "The upload commands didn't run at the same time."


def measure_upload_peak_memory(round_number: int) -> dict[str, float]:
    restart_cache_and_clear_file_caches()
    client.succeed(f"{get_upload_command()} $(nix-store --add /root/small-package-{round_number})")
    sync_and_wait_for_vms_idle(machines_qemu)
    memory_before_kib = {vm.name: start_memory_log_and_return_initial_use(vm) for vm in (server, client)}
    with limit_client_bandwidth():
        upload_all_packages_at_once(round_number)
    sync_and_wait_for_vms_idle(machines_qemu)
    peak_memory_kib = {vm.name: max(stop_memory_recording(vm)) for vm in (server, client)}
    print(f"Memory use in KiB: {memory_before_kib} before the uploads, {peak_memory_kib} at most")
    return {
        "server": peak_memory_kib["server"] / 1024,
        "client": (peak_memory_kib["client"] - memory_before_kib["client"]) / 1024,
    }


def measure(selected_input: str) -> None:
    peaks = [measure_upload_peak_memory(round_number) for round_number in range(ROUND_COUNT)]
    print(f"Results in MiB: {peaks}")
    save_metric_value("peak_cache_server_total_memory_mib", statistics.median(peak["server"] for peak in peaks))
    save_metric_value("peak_upload_client_memory_increase_mib", statistics.median(peak["client"] for peak in peaks))


def check(selected_input: str) -> None:
    for round_number in range(ROUND_COUNT):
        packages = client.succeed(f"cat {package_paths_file(round_number)}").split()
        client.succeed(create_download_command(*packages), f"rm --recursive --force {EMPTY_STORE_DIR}")
