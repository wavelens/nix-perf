# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from collections import Counter
from urllib.parse import parse_qs, urlsplit

UPLOAD_PROGRAMS_PER_CLIENT = 8
PACKAGES_PER_UPLOAD_PROGRAM = 25
CONNECTIONS_PER_CLIENT = 64
REQUEST_SECONDS = 60
WARM_UP_PACKAGES_PER_CLIENT = 200
EMPTY_BODY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def get_packages_per_client() -> int:
    return int(client.succeed("cat /etc/packages-per-client"))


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


def start_half_package_uploads(half: int) -> None:
    upload_and_save_finish_time = f"{get_upload_command()} \"$@\" && date +%s.%N >> /root/upload-finish-times-{half}"
    uploads = f"xargs --max-procs={UPLOAD_PROGRAMS_PER_CLIENT} --max-args={PACKAGES_PER_UPLOAD_PROGRAM}"
    uploads += f" sh -c {shlex.quote(upload_and_save_finish_time)} upload < /root/half-{half}"
    save_result = f"{uploads} && echo finished > /root/uploads-{half} || echo failed > /root/uploads-{half}"
    run_command_on_all_clients(f"({save_result}) > /root/upload.log 2>&1 &")


def get_finished_upload_results(half: int) -> list[str]:
    results = run_command_on_all_clients(f"if [ -e /root/uploads-{half} ]; then cat /root/uploads-{half}; fi")
    return [result.strip() for result in results if result]


def wait_until_first_client_has_nothing_to_upload(half: int) -> None:
    wait_for_condition(lambda: get_finished_upload_results(half))


def wait_for_uploads_or_fail(half: int) -> None:
    clients = running_vms_for_machine_name("client")
    wait_for_condition(lambda: len(get_finished_upload_results(half)) == len(clients))
    if "failed" in get_finished_upload_results(half):
        find_errors = "grep --text --ignore-case --extended-regexp 'error|fail|❌|[45][0-9]{2} [a-z]' /root/upload.log"
        logs = run_command_on_all_clients(f"({find_errors} || cat /root/upload.log) | tail --lines=5")
        raise RuntimeError(f"Upload failed. Last errors in each client log: {logs}")


def combined_upload_rate_all_programs_running(half: int) -> float:
    results = run_command_on_all_clients(f"cat /root/upload-finish-times-{half}")
    finish_times = [sorted(float(line) for line in result.split()) for result in results]
    start = max(times[0] for times in finish_times)
    end = min(times[-UPLOAD_PROGRAMS_PER_CLIENT - 1] for times in finish_times)
    assert start < end, "One client had no packages left before all clients finished their first upload."
    finished_programs = sum(start < finish_time <= end for times in finish_times for finish_time in times)
    return finished_programs * PACKAGES_PER_UPLOAD_PROGRAM / (end - start)


def collect_uploaded_package_urls(half: int) -> None:
    url, curl_options, _ = get_cache_url_and_sign_options()
    narinfo_files = rf"s|^/nix/store/([a-z0-9]{{32}})-.*|url = {url}/\1.narinfo\noutput = \1.narinfo|"
    download = f"curl --fail --silent --show-error --compressed --parallel --parallel-max 64 {curl_options} --config -"
    found_packages = run_command_on_all_clients(
        f"mkdir /root/narinfos-{half} && cd /root/narinfos-{half}"
        f" && sed --regexp-extended '{narinfo_files}' /root/half-{half} | {download}"
        f" && sed --quiet 's|^URL: |{url}/|p' *.narinfo > /root/urls-{half}"
        f" && wc --lines < /root/urls-{half}"
        f" && printf '{url}/%s\\n' *.narinfo >> /root/urls-{half}"
    )
    expected = get_packages_per_client() // 2
    assert all(int(found) == expected for found in found_packages), (
        f"Each client uploaded {expected} packages, but the cache has {found_packages}."
    )


def get_request_command(result_name: str) -> str:
    _, _, sign_options = get_cache_url_and_sign_options()
    return (
        f"oha --no-tui --redirect 1 --worker-threads 2 -c {CONNECTIONS_PER_CLIENT} {sign_options}"
        f" --output-format json --output /root/{result_name}.json --urls-from-file /root/urls-1"
    )


def get_successful_requests_per_second(result_name: str) -> float:
    results = [json.loads(result) for result in run_command_on_all_clients(f"cat /root/{result_name}.json")]
    answers: Counter[str] = Counter()
    for result in results:
        answers.update(result["statusCodeDistribution"])
        answers.update(result["errorDistribution"])
    # oha counts the requests that are still open when the test stops it as errors.
    del answers["aborted due to deadline"]
    assert answers["200"] >= 0.99 * answers.total(), f"More than 1% of the requests failed: {dict(answers)}"
    return answers["200"] / max(result["summary"]["total"] for result in results)


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    run_command_on_all_clients(
        create_packages_command(
            get_packages_per_client() + WARM_UP_PACKAGES_PER_CLIENT, f"{selected_input}-$HOSTNAME"
        )
        + f" && head --lines={WARM_UP_PACKAGES_PER_CLIENT} /root/package-paths > /root/half-0"
        f" && tail --lines=+{WARM_UP_PACKAGES_PER_CLIENT + 1} /root/package-paths"
        f" | split --lines={get_packages_per_client() // 2} --numeric-suffixes=1 --suffix-length=1 - /root/half-"
    )
    start_half_package_uploads(0)
    wait_for_uploads_or_fail(0)
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    start_half_package_uploads(1)
    wait_for_uploads_or_fail(1)
    save_metric_value("uploads_per_second", combined_upload_rate_all_programs_running(1))
    collect_uploaded_package_urls(1)

    run_command_on_all_clients(f"{get_request_command('requests')} -z {REQUEST_SECONDS}s")
    save_metric_value("requests_per_second", get_successful_requests_per_second("requests"))

    run_command_on_all_clients(
        "systemd-run --unit=request-packages --property=KillSignal=SIGINT"
        f" {get_request_command('requests-during-uploads')} -z 1d"
    )
    start_half_package_uploads(2)
    wait_until_first_client_has_nothing_to_upload(2)
    run_command_on_all_clients("systemctl stop request-packages.service")
    save_metric_value(
        "requests_per_second_during_uploads", get_successful_requests_per_second("requests-during-uploads")
    )
    wait_for_uploads_or_fail(2)
    save_metric_value("uploads_per_second_during_requests", combined_upload_rate_all_programs_running(2))


def check(selected_input: str) -> None:
    collect_uploaded_package_urls(2)
    samples = "".join(run_command_on_all_clients("shuf --head-count=100 /root/half-2")).split()
    download = ["nix-store", "--realise", *samples, "--store", "/root/empty-store"]
    download += ["--option", "substituters", get_binary_cache_url()]
    download += ["--option", "trusted-public-keys", nix_signing_public_key()]
    client.succeed(shlex.join(download))
