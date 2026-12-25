# Website

A static website for the results in the `results/` and `local-results/` folders in `benchmark/`. Tests each get their own section with graphs. The name and description come from the test's `default.nix`. Measured tests show the ones stored in their run. Visitors choose tools and metrics.

- `nix build .#website` builds the website.
- `nix run .#website -- <folder> --preview <results>` also shows results from any other folder.
- The pages live in `templates/`.
- Styles and scripts live in `page_files/`.
