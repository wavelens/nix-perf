# Website

A static website for the results in the `results/` folders in `benchmark/`. Tests each get their own section with graphs. The name and description come from the test's `default.nix`. Visitors choose tools and metrics.

- `nix build .#website` builds the website.
- `nix run .#website -- <folder> --preview <results>` also shows local results.
- The pages live in `templates/`.
- Styles and scripts live in `page_files/`.
