# Website

A static website for the results in the `results/` and `local-results/` folders in `benchmark/`. The start page lists all tests by category and each test has its own page with graphs. New tests appear automatically with the name from their `default.nix`. The description of a measured test comes from its run.

GitHub Actions publishes the website at https://wavelens.github.io/nix-perf/ on every push to `main`.

- `nix build .#website` builds the website.
- `nix run .#website -- <folder> --preview <results>` also shows results from any other folder.
- The pages live in `templates/`.
- Styles and scripts live in `page_files/`.
