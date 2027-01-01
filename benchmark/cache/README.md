# Binary Caches

A comparison of how fast binary caches for Nix accept and deliver packages.

## Tools

- `gradient-file`: Gradient with its packages on the disk of the server
- `gradient-s3`: Gradient with its packages in the S3 storage. All downloads go through the server.
- `niks3`: The server only manages uploads. Clients download directly from the S3 storage.
- `attic`: attic with PostgreSQL and its packages in the S3 storage, the setup that its documentation describes for permanent use. It splits packages of 64 KiB or more into parts and stores equal parts only once.
- `harmonia`: Serves the Nix store of the server. It has no upload, so clients copy packages into this store over SSH.
- `nix-s3-direct`: No cache server. Nix itself uploads to the S3 storage and downloads from it. This shows how much time a cache server adds or saves.

Gradient keeps up to 16 GiB of recently requested packages in memory. The Gradient developers chose this size for the benchmark. The default is 512 MiB. Gradient never fetches packages from other caches.

Gradient and niks3 come from their `main` branches. attic and harmonia come from nixpkgs. The attic server can open 65,536 files instead of 1024, as many as harmonia. Otherwise it stops accepting connections from 16 clients. `flake.lock` pins the commits and the report shows them.

## Tests

- `download-closure`: Download one of 6 programs with all its dependencies into an empty Nix store
- `download-closure-slow-s3`: The same download, but the S3 storage answers 20 ms later
- `tiny-package-upload-download`: 16 clients upload 500,000 random packages of 3 KB and request random packages, first separately, then at the same time. The results are uploads and requests per second.
- `tiny-package-upload-download-32k`: the same test with 32,000 packages, for a quick comparison with `--size single`
- `missing-package-404-benchmark`: One client asks for 10,000 packages that the cache doesn't have, over one connection. The cache holds 32,000 other packages. An empty web server shows the fastest possible time.
- `already-cached-upload-benchmark`: One client uploads 10,000 packages that the cache already has, without and with a network delay of 20 ms.
- `ci-network-delay-upload-benchmark`: One client uploads new packages with a network delay of 20 ms and 80 ms. The results show how many network round trips an upload waits for, with 1,000 packages and with a single package.
- `new-package-dependency-upload-benchmark`: One client uploads 500 new packages of 8 KiB with a network delay of 20 ms. The results are the times for packages without dependencies between them and for packages in 50 levels of dependencies.
- `new-package-upload-slow-s3`: One client uploads 500 new packages of 8 KiB, in turns with an S3 storage that answers 20 ms later and without this delay. The results are both times.
- `new-package-cached-dependencies-upload-benchmark`: One client uploads new packages of 8 KiB, each with its own command. In one case, each package needs 2,000 other packages that the cache already has. In the other case, it needs none. The results are the times per command.
- `delayed-large-package-upload-benchmark`: One client uploads packages of 256 MiB over a network with 1 Gbit/s, in turns with a network delay of 100 ms and without. The results are both times.
- `ci-network-delay-download-benchmark`: One client downloads 500 packages with a network delay of 100 ms and 400 ms. The results show how many network round trips a download waits for, with and without dependencies between the packages and how many connections it opens.
- `s3-request-count-benchmark`: One client uploads a program with all its dependencies and downloads it again. The results show how many requests to the S3 storage each package needs.
- `large-package-upload-download-benchmark`: One client uploads and downloads a package with a single file of 2 GiB. The results are speed, processor time and compression.
- `tool-feature-support-benchmark`: One client uses build logs, content-addressed packages, file lists, debug symbols, interrupted downloads and protected packages. The result is a table that shows which cache supports which feature.
- `many-files-package-benchmark`: One client uploads and downloads the source code of nixpkgs, a package with 56,000 small files, and a package with the same amount of data in a single file.
- `concurrent-upload-memory-benchmark`: One client uploads 16 packages of 256 MiB at the same time. The results show how much additional memory the server and the client need.
- `same-package-upload-benchmark`: 8 clients upload the same 301 new packages at the same time. Other rounds have each client upload its own packages. Results show the time, how many times each package was sent and the number of successful upload commands.
- `same-package-download-benchmark`: 8 clients download the same package of 512 MiB at the same time. In other rounds, one client downloads it alone. The results are both times and the CPU time of the server and the S3 storage.
- `download-during-slow-downloads-benchmark`: One client downloads 3,000 small packages while 250 downloads with a limit of 64 KiB per second are open. In other rounds, nobody else uses the cache. The results are both times.
- `download-during-large-uploads-benchmark`: One client downloads a package with 1,000 dependencies while another client uploads four new packages of 48 MiB per second. In other rounds, nobody uploads. The results are both times and the upload speed.
- `garbage-collection-benchmark`: One client uploads 60,100 packages and the cache deletes the 10,100 packages that are older than 14 days, in two runs. The results are the time per deleted package and the time to find a few unused packages.
- `upload-while-deleting-old-packages-benchmark`: One client uploads new packages of 3 KB, one after another, while the cache deletes 10,000 old packages. The results are the time per upload with and without the deletion.
- `storage-per-package-rebuild`: Upload many packages with a total size of 1 GiB to a binary cache. Then upload three rebuilds of all these packages. The rebuilds differ only in the store paths inside the files. The results show the storage needed for the first upload and the additional storage for each rebuild.

The download tests use a server with 32 GiB of memory and a client and an S3 storage with 8 GiB each. All three have 4 CPU cores. The tests for missing, already cached and unused packages, the test with uploads during a deletion, the tests with a network delay and the test that counts S3 requests use the same machines. The tests with tiny packages use the same server and S3 storage, but 16 clients with 2 CPU cores and 4 GiB of memory each. One measurement needs about 110 GiB of memory. The upload and download tests with the same packages use 8 such clients and a server with 8 CPU cores. The test with a download during large uploads uses the same server and two clients with 8 CPU cores and 16 GiB of memory each.

The S3 storage is Garage, set up in `cache_storage.nix`. It also runs for tools that don't use it.

## Topics

The overview page shows one number per topic and tool: how many times worse the tool is than the baseline tool of `topics.nix`, as the geometric mean over the tests of the topic. [How nix-perf Measures](../../docs/how-it-measures.md#summary-by-topic) describes the method. `topics.nix` names the baseline tool and lists the topics, and each test names its topic and the one metric that counts in its `default.nix`.

| Topic | Tests | Metric of each test |
| --- | --- | --- |
| Uploading new packages | `ci-network-delay-upload-benchmark` | `ms_per_new_package_with_20_ms_network_delay` |
| | `new-package-dependency-upload-benchmark` | `upload_packages_in_50_levels_seconds` |
| | `new-package-upload-slow-s3` | `upload_with_storage_delay_seconds` |
| | `tiny-package-upload-download`, `tiny-package-upload-download-32k` | `uploads_per_second` |
| | `many-files-package-benchmark` | `upload_many_files_seconds` |
| | `large-package-upload-download-benchmark` | `upload_mib_per_second` |
| | `delayed-large-package-upload-benchmark` | `package_upload_100ms_delay_median_seconds` |
| Uploads of known packages | `already-cached-upload-benchmark` | `ms_per_cached_package` |
| | `new-package-cached-dependencies-upload-benchmark` | `upload_with_cached_dependencies_ms` |
| Downloading packages | `download-closure`, `download-closure-slow-s3` | `seconds` |
| | `ci-network-delay-download-benchmark` | `round_trips_per_download_command_with_500_packages_in_50_levels` |
| | `missing-package-404-benchmark` | `ms_per_missing_package` |
| Many clients at once | `same-package-upload-benchmark` | `seconds_until_8_machines_upload_same_packages_to_cache` |
| | `same-package-download-benchmark` | `download_seconds_8_clients` |
| | `download-during-slow-downloads-benchmark` | `download_seconds_with_250_slow_downloads` |
| | `download-during-large-uploads-benchmark` | `download_seconds_during_large_uploads` |
| Deleting old packages | `garbage-collection-benchmark` | `ms_per_deleted_package` |
| | `upload-while-deleting-old-packages-benchmark` | `ms_per_upload_while_deleting_packages` |
| Memory and storage | `concurrent-upload-memory-benchmark` | `peak_cache_server_total_memory_mib` |
| | `storage-per-package-rebuild` | `first_upload_stored_percent_of_uncompressed_package_size` |

- This grouping is a first proposal. Every test counts with the value of its hardest case, for example the upload with a network delay or the download during uploads.
- The two variants of the download test and of the test with tiny packages each count as a test of their own.
- "Downloading packages" counts the round trips in `ci-network-delay-download-benchmark`, because that test reports no time.
- "Memory and storage" uses the storage of the first upload, which every package needs. The additional storage of a rebuild doesn't count.
- `s3-request-count-benchmark` and `tool-feature-support-benchmark` have no topic. Tools without S3 storage have no requests to count.
