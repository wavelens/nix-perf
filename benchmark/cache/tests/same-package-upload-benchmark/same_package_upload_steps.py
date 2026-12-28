# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics
from dataclasses import dataclass
from functools import partial

SAME_PACKAGE_ROUNDS = 20
DIFFERENT_PACKAGE_ROUNDS = 10
LEVEL_COUNT = 10
PACKAGES_PER_LEVEL = 30
PACKAGE_SIZES_KIB = (256, 8, 8, 8, 8, 8)
MAX_UPLOAD_COMMANDS_PER_CLIENT = 5
MAX_SECONDS_BETWEEN_STARTS = 0.5


@dataclass
class RoundResult:
    seconds: float
    sent_bytes_by_client: list[int]
    started_commands: int


def sync_client_clocks() -> None:
    def set_clock_and_check_difference(vm: Any) -> bool:
        vm.succeed(f"date --set=@{time.time()}")
        before = time.time()
        vm_time = float(vm.succeed("date +%s.%N"))
        after = time.time()
        return after - before < 0.1 and before - 0.1 < vm_time < after + 0.1

    for vm in running_vms_for_machine_name("client"):
        wait_for_condition(partial(set_clock_and_check_difference, vm), timeout_seconds=60)


def create_package_set(name: str, salt: str) -> None:
    create_packages = create_text_packages_command(salt, LEVEL_COUNT, PACKAGES_PER_LEVEL, PACKAGE_SIZES_KIB)
    run_command_on_all_clients(f"{create_packages} > /root/{name}")


def run_parallel_client_uploads(upload_command: str, package_set: str) -> RoundResult:
    sync_and_wait_for_vms_idle(machines_qemu)
    read_sent_bytes = "cat /sys/class/net/eth1/statistics/tx_bytes"
    bytes_before = run_command_on_all_clients(read_sent_bytes)
    start = time.time() + 2
    outputs = run_command_on_all_clients(
        f"sleep $(awk \"BEGIN {{ print {start} - $(date +%s.%N) }}\") && date +%s.%N\n"
        f"for command in $(seq {MAX_UPLOAD_COMMANDS_PER_CLIENT}); do\n"
        f"  if XDG_CACHE_HOME=$(mktemp --directory) {upload_command} $(cat /root/{package_set}) > /root/upload.log 2>&1\n"
        "  then date +%s.%N && exit\n"
        "  else tail --lines=20 /root/upload.log | tr '\\n' ' ' && echo\n"
        "  fi\n"
        "done\n"
        "echo failed"
    )
    bytes_after = run_command_on_all_clients(read_sent_bytes)

    lines_by_client = [output.splitlines() for output in outputs]
    errors = [error for lines in lines_by_client for error in lines[1:-1]]
    if errors:
        print(f"Upload errors for {package_set}: {errors}")
    if any(lines[-1] == "failed" for lines in lines_by_client):
        raise ToolFailure(f"An upload failed {MAX_UPLOAD_COMMANDS_PER_CLIENT} times.\n{errors[-1]}")
    starts = [float(lines[0]) for lines in lines_by_client]
    assert max(starts) - start < MAX_SECONDS_BETWEEN_STARTS, f"The uploads started at {starts} instead of {start}."
    return RoundResult(
        seconds=max(float(lines[-1]) for lines in lines_by_client) - start,
        sent_bytes_by_client=[
            int(after) - int(before) for before, after in zip(bytes_before, bytes_after, strict=True)
        ],
        started_commands=len(outputs) + len(errors),
    )


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    sync_client_clocks()
    create_package_set("warm-up", f"{selected_input}-warm-up")
    for round_number in range(SAME_PACKAGE_ROUNDS):
        create_package_set(f"same-{round_number}", f"{selected_input}-same-{round_number}")
    for round_number in range(DIFFERENT_PACKAGE_ROUNDS):
        create_package_set(f"different-{round_number}", f"{selected_input}-different-{round_number}-$HOSTNAME")
    run_parallel_client_uploads(get_upload_command(), "warm-up")
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    upload_command = get_upload_command()
    same: list[RoundResult] = []
    different: list[RoundResult] = []
    for round_number in range(DIFFERENT_PACKAGE_ROUNDS):
        same.append(run_parallel_client_uploads(upload_command, f"same-{2 * round_number}"))
        different.append(run_parallel_client_uploads(upload_command, f"different-{round_number}"))
        same.append(run_parallel_client_uploads(upload_command, f"same-{2 * round_number + 1}"))
    print(f"Same packages: {same}\nDifferent packages: {different}")

    seconds_same = statistics.median(result.seconds for result in same)
    save_metric_value("seconds_until_8_machines_upload_same_packages_to_cache", seconds_same)
    seconds_different = statistics.median(result.seconds for result in different)
    save_metric_value("seconds_until_8_machines_upload_different_packages", seconds_different)
    bytes_per_package_set = statistics.median(sent for result in different for sent in result.sent_bytes_by_client)
    bytes_same = statistics.median(sum(result.sent_bytes_by_client) for result in same)
    save_metric_value("package_upload_copies", bytes_same / bytes_per_package_set)
    needed_commands = sum(len(result.sent_bytes_by_client) for result in same + different)
    started_commands = sum(result.started_commands for result in same + different)
    save_metric_value("upload_command_success_percent", 100 * needed_commands / started_commands)


def check(selected_input: str) -> None:
    packages = "".join(run_command_on_all_clients("sed --separate '$a\\' /root/same-* /root/different-*")).split()
    client.succeed(create_download_command(*sorted(set(packages))))
