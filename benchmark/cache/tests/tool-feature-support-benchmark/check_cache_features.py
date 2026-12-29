# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from urllib.parse import parse_qs, urljoin, urlsplit

DOWNLOAD_TIMEOUT_SECONDS = 300
INDEX_TIMEOUT_SECONDS = 60
LARGE_PACKAGE_MIB = 64
DOWNLOAD_WITH_INTERRUPTION_SCRIPT = """
received() { cat /sys/class/net/eth1/statistics/rx_bytes; }
start=$(received)
(%s) > /root/download.log 2>&1 &
while kill -0 $! 2> /dev/null && [ $(($(received) - start)) -lt %d ]; do sleep 0.05; done
iptables --insert OUTPUT --out-interface eth1 --protocol tcp --jump REJECT --reject-with tcp-reset
while kill -0 $! 2> /dev/null && ! grep --quiet retrying /root/download.log; do sleep 0.05; done
iptables --delete OUTPUT --out-interface eth1 --protocol tcp --jump REJECT --reject-with tcp-reset
wait $! || { cat /root/download.log >&2; exit 1; }
"""


def text_package_arguments(salt: str, content_addressed: bool) -> str:
    arguments = ["--argstr", "salt", salt, "--arg", "contentAddressed", json.dumps(content_addressed)]
    return shlex.join(["/etc/text-package.nix", *arguments])


def build_and_upload_text_package(arguments: str) -> str:
    derivation = client.succeed(f"nix-instantiate {arguments}").strip()
    output = client.succeed(f"nix-store --realise {derivation}").strip()
    upload_with_build_data(output, derivation)
    return derivation


def save_cache_file(name: str) -> None:
    url = urlsplit(get_binary_cache_url())
    command = ["curl", "--fail", "--silent", "--show-error", "--location"]
    if url.scheme == "s3":
        options = {key: values[0] for key, values in parse_qs(url.query).items()}
        command += ["--aws-sigv4", f"aws:amz:{options['region']}:s3", f"{options['endpoint']}/{url.netloc}/{name}"]
        request = f"{shlex.join(command)} --user $AWS_ACCESS_KEY_ID:$AWS_SECRET_ACCESS_KEY"
    else:
        request = shlex.join([*command, f"{url.geturl()}/{name}"])
    decompress = "zstd --decompress --force --stdout /root/response > /root/cache-file"
    run_client_command_with_timeout(f"{request} > /root/response && {decompress}", DOWNLOAD_TIMEOUT_SECONDS)


def check_build_logs(salt: str) -> None:
    derivation = build_and_upload_text_package(text_package_arguments(salt, content_addressed=False))
    read_log = f"nix log --store {EMPTY_STORE_DIR} --substituters {shlex.quote(get_binary_cache_url())} {derivation}"
    log = run_client_command_with_timeout(read_log, DOWNLOAD_TIMEOUT_SECONDS)
    if f"log of {salt}" not in log:
        raise ToolFailure(f"The cache returned another log: {log}")


def check_content_addressed_packages(salt: str) -> None:
    arguments = text_package_arguments(salt, content_addressed=True)
    build_and_upload_text_package(arguments)
    derivation = client.succeed(f"nix-instantiate --store {EMPTY_STORE_DIR} {arguments}").strip()
    run_client_command_with_timeout(f"{create_download_command(derivation)} --max-jobs 0", DOWNLOAD_TIMEOUT_SECONDS)


def check_file_lists(salt: str) -> None:
    package = client.succeed("realpath /etc/debug-symbols").strip()
    upload_with_build_data(package)
    save_cache_file(f"{Path(package).name[:32]}.ls")
    files = json.loads(client.succeed("cat /root/cache-file"))
    assert files["root"]["entries"]["lib"]["type"] == "directory", files


def check_debug_symbols(salt: str) -> None:
    package = client.succeed("realpath /etc/debug-symbols").strip()
    upload_with_build_data(package)
    find_file = f"cd {package}/lib/debug/.build-id && find . -name '*.debug' | sort | head --lines=1"
    build_id_file = client.succeed(find_file).strip().removeprefix("./").replace("/", "")
    index_file = f"debuginfo/{build_id_file}"
    errors = []

    def save_index_file() -> bool:
        try:
            save_cache_file(index_file)
        except ToolFailure as error:
            errors.append(error)
            return False
        return True

    try:
        wait_for_condition(save_index_file, INDEX_TIMEOUT_SECONDS)
    except TimeoutError:
        raise errors[-1] from None
    location = json.loads(client.succeed("cat /root/cache-file"))
    save_cache_file(urljoin(index_file, location["archive"]))
    symbols = f"/{location['member'].lstrip('/')}"
    client.succeed(f"nix nar cat /root/cache-file {symbols} | cmp - {package}{symbols}")


def check_resumed_downloads(salt: str) -> None:
    package = client.succeed(
        f"head --bytes={LARGE_PACKAGE_MIB}M /dev/urandom > /root/large-package && nix-store --add /root/large-package"
    ).strip()
    upload_with_build_data(package)
    download = f"{create_download_command(package)} --option download-speed 4096"
    script = DOWNLOAD_WITH_INTERRUPTION_SCRIPT % (download, LARGE_PACKAGE_MIB * 2**20 // 4)
    run_client_command_with_timeout(script, DOWNLOAD_TIMEOUT_SECONDS)
    client.succeed("grep 'retrying from offset' /root/download.log")


def check_protected_packages(salt: str) -> None:
    configure_cache_retention()
    packages = {}
    for name in ("protected", "unused", "used"):
        packages[name] = client.succeed(f"echo {salt} > /root/{name} && nix-store --add /root/{name}").strip()
        upload_with_build_data(packages[name])
    protect_package_from_deletion(packages["protected"])
    advance_vm_clocks(days=15)
    delete_unused_cache_packages([packages["used"]])
    status, _ = client.execute(create_download_command(packages["unused"]))
    assert status != 0, "The cache still has the unused package after the deletion."
    run_client_command_with_timeout(create_download_command(packages["protected"]), DOWNLOAD_TIMEOUT_SECONDS)


FEATURE_CHECKS = {
    "build-logs": check_build_logs,
    "content-addressed-packages": check_content_addressed_packages,
    "file-lists": check_file_lists,
    "debug-symbols": check_debug_symbols,
    "resumed-downloads": check_resumed_downloads,
    "protected-packages": check_protected_packages,
}


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()


def find_feature_error(feature: str, salt: str) -> str | None:
    replace_empty_store_with_tmpfs()
    try:
        FEATURE_CHECKS[feature](salt)
    except ToolFailure as error:
        return str(error)
    return None


def find_error_with_feature_setting(feature: str, salt: str) -> str | None:
    server.succeed(f"/run/booted-system/specialisation/{feature}/bin/switch-to-configuration test")
    wait_until_cache_accepts_uploads()
    error = find_feature_error(feature, salt)
    server.succeed("/run/booted-system/bin/switch-to-configuration test")
    wait_until_cache_accepts_uploads()
    return error


def measure(selected_input: str) -> None:
    for feature in FEATURE_CHECKS:
        error = find_feature_error(feature, f"{selected_input}-{feature}")
        setting_file = f"/run/booted-system/specialisation/{feature}/etc/feature-setting"
        if error is None or server.execute(f"test -e {setting_file}")[0] != 0:
            save_feature_support(feature, error)
            continue
        reason = f"This works only with {server.succeed(f'cat {setting_file}')}. Otherwise the error is:\n{error}"
        error = find_error_with_feature_setting(feature, f"{selected_input}-{feature}-setting")
        save_feature_support(feature, error, reason if error is None else None)


def check(selected_input: str) -> None:
    pass
