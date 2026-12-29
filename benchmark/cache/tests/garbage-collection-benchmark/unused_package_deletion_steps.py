# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

GROUP_COUNTS = {"unused-many": 100, "unused-few": 1, "used": 500}

uploaded_file_counts: dict[str, int] = {}


def time_deleting_unused_packages(unused_set: str, used_sets: list[str]) -> float:
    used_packages = [path for name in used_sets for path in read_group_top_store_paths(name)]
    files_after = count_cached_files() - uploaded_file_counts[unused_set]
    sync_and_wait_for_vms_idle(machines_qemu)
    advance_vm_clocks(days=5)
    start = time.monotonic()
    delete_unused_cache_packages(used_packages)
    seconds = time.monotonic() - start
    # The object counter of the S3 storage can be a moment late.
    wait_for_condition(lambda: count_cached_files() == files_after, timeout_seconds=30)
    return seconds


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    configure_cache_retention()
    for set_name, group_count in GROUP_COUNTS.items():
        if uploaded_file_counts:
            advance_vm_clocks(days=5)
        uploaded_file_counts[set_name] = upload_package_set(set_name, group_count, selected_input)
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    seconds_many = time_deleting_unused_packages("unused-many", ["unused-few", "used"])
    seconds_few = time_deleting_unused_packages("unused-few", ["used"])
    extra_packages = (GROUP_COUNTS["unused-many"] - GROUP_COUNTS["unused-few"]) * GROUP_PACKAGE_COUNT
    save_metric_value("ms_per_deleted_package", (seconds_many - seconds_few) * 1000 / extra_packages)
    save_metric_value("gc_delete_100_unused_from_50000_seconds", seconds_few)


def check(selected_input: str) -> None:
    check_only_used_packages_stay(["unused-many", "unused-few"], "used")
