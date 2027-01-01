# Website

A static website for the results in the `results/` and `local-results/` folders in `benchmark/`. The start page lists all tests by category. Each category has an overview page with a table of all tests and tools that marks the best and second best results. Above it, a small table shows one number per topic and tool if the category has a `topics.nix`, and "Show Rendered Image" opens these numbers as a chart. The files `summary-by-topic-light.svg` and `summary-by-topic-dark.svg` next to it have fixed colors for the README of the repository. Tests each have a dedicated page with graphs. Those pages show the latest run results for each tool. The "Published only" switch can hide unofficial runs. Browsers store this choice in a cookie. New tests appear automatically with the name from their `default.nix`. The description of a measured test comes from its run.

GitHub Actions publishes the website at https://wavelens.github.io/nix-perf/ on every push to `main`.

- `nix build .#website` builds the website.
- `nix run .#website -- <folder> --preview <results>` also shows results from any other folder.
- The pages live in `templates/`.
- Styles and scripts live in `page_files/`.
