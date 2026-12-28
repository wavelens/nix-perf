# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from collections import Counter

S3_WRITE_PRICE_REQUEST_NAMES = {
    "CompleteMultipartUpload",
    "CopyObject",
    "CreateMultipartUpload",
    "ListMultipartUploads",
    "ListObjects",
    "ListObjectsV2",
    "ListParts",
    "PostObject",
    "PutObject",
    "UploadPart",
    "UploadPartCopy",
}
S3_FREE_REQUEST_NAMES = {"AbortMultipartUpload", "DeleteObject", "DeleteObjects"}
S3_SERVER_ERRORS = "server errors"


def read_s3_request_counts() -> Counter[str]:
    metrics = storage.succeed("curl --fail --silent --max-time 20 --retry 3 http://127.0.0.1:3903/metrics")
    requests = re.findall(r'^api_s3_request_counter\{api_endpoint="(\w+)"\} (\d+)', metrics, re.MULTILINE)
    server_errors = re.findall(r'^api_s3_error_counter\{.*status_code="5\d+".*\} (\d+)', metrics, re.MULTILINE)
    return Counter({name: int(count) for name, count in requests} | {S3_SERVER_ERRORS: sum(map(int, server_errors))})


def get_unchanged_s3_request_counts() -> Counter[str]:
    def read_unchanged_counts() -> list[Counter[str]]:
        before = read_s3_request_counts()
        time.sleep(10)
        after = read_s3_request_counts()
        if after != before:
            print(f"The S3 storage still receives requests: {after - before}")
        return [after] if after == before else []

    sync_and_wait_for_vms_idle(machines_qemu)
    return wait_for_condition(read_unchanged_counts, timeout_seconds=300)[0]


def count_s3_requests_of_client_command(command: str) -> Counter[str]:
    before = get_unchanged_s3_request_counts()
    client.succeed(command)
    requests = get_unchanged_s3_request_counts() - before
    assert not requests[S3_SERVER_ERRORS], f"The S3 storage reported errors: {requests}"
    return requests


def get_program_store_path(selected_input: str) -> str:
    return str(client.succeed(f"realpath /etc/package-links/{selected_input}")).strip()


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    client.succeed(
        "echo small > /root/small-package",
        f"{get_upload_command()} $(nix-store --add /root/small-package)",
    )


def measure(selected_input: str) -> None:
    program = get_program_store_path(selected_input)
    package_count = int(client.succeed(f"nix-store --query --requisites {program} | wc --lines"))

    upload = f"XDG_CACHE_HOME=$(mktemp --directory) {get_upload_command()} {program}"
    upload_requests = count_s3_requests_of_client_command(upload)
    if not upload_requests:
        raise ToolFailure("The tool doesn't use the S3 storage.")

    restart_cache_and_clear_file_caches()
    download_requests = count_s3_requests_of_client_command(create_download_command(program))
    print(f"S3 requests for {package_count} packages. Upload: {upload_requests}, download: {download_requests}")

    def count_paid_requests_per_package(requests: Counter[str]) -> float:
        return sum(count for name, count in requests.items() if name not in S3_FREE_REQUEST_NAMES) / package_count

    save_metric_value(
        "s3_put_post_list_requests_per_uploaded_package",
        sum(upload_requests[name] for name in S3_WRITE_PRICE_REQUEST_NAMES) / package_count,
    )
    save_metric_value("s3_non_delete_requests_per_uploaded_package", count_paid_requests_per_package(upload_requests))
    save_metric_value(
        "s3_non_delete_requests_per_downloaded_package", count_paid_requests_per_package(download_requests)
    )


def check(selected_input: str) -> None:
    program = get_program_store_path(selected_input)
    client.succeed(f"nix store verify --recursive --no-trust --store {EMPTY_STORE_DIR} {program}")
