# Binary Caches

A comparison of how fast binary caches for Nix deliver packages.

## Tools

- `gradient-file`: Gradient with its packages on the disk of the server
- `gradient-s3`: Gradient with its packages in the S3 storage. All downloads go through the server.
- `niks3`: The server only manages uploads. Clients download directly from the S3 storage.
- `harmonia`: Serves the Nix store of the server without an upload
- `nix-s3-direct`: No cache server. Nix itself uploads to the S3 storage and downloads from it. This shows how much time a cache server adds or saves.

Gradient and niks3 come from their `main` branches. `flake.lock` pins the commits and the report shows them.

## Tests

- `download-closure`: Download one of 6 programs with all its dependencies into an empty Nix store
- `download-closure-slow-s3`: The same download, but the S3 storage answers 20 ms later

All tests use a server, a client and an S3 storage with 4 CPU cores and 8 GiB of memory each. The S3 storage is Garage, set up in `cache_storage.nix`. It also runs for tools that don't use it.

Nobody has run these tests in virtual machines yet.
