# Repository Guidelines

## Coding Style & Naming Conventions

Follow the repository's existing coding style, naming conventions, and formatting configuration. Keep code readable, maintainable, and consistent with the surrounding implementation.

## Change Scope

Keep changes focused on the requested task. Avoid unrelated refactoring, unnecessary abstractions, and new dependencies unless justified.

## Error Handling

Handle expected operational failures and invalid user input explicitly. Distinguish recoverable errors from programming bugs and violated internal invariants. Do not silently suppress errors.

## Testing Guidelines

Add or update tests for changed behavior, including relevant edge cases and failure paths. Run the relevant tests and formatting checks before submitting changes.

On a feature branch, run these commands from the repository root before pushing.

```sh
uv run --project skills/ksp-pilot --python 3.11 --locked python -m unittest discover -s tests -v
uv run --project skills/ksp-pilot --python 3.11 --locked ruff format --check skills/ksp-pilot tests
```

Local discovery runs the shared tests and skips tests for other operating systems. Use the fake backend in `tests/shared/fake_backend.py` for flight tests. The suite needs no running KSP instance or kRPC server.

Push the feature branch with `git push -u origin HEAD` to trigger the **Tests** workflow. Each GitHub Actions runner runs `tests/shared` and its own suite in `tests/linux`, `tests/macOS` or `tests/windows`. Linux also checks formatting.

Check the run for the latest commit in GitHub Actions or use the GitHub CLI from the feature branch. Replace `<run-id>` with the push run ID from the first command.

```sh
gh run list --event push --commit "$(git rev-parse HEAD)"
gh run watch <run-id> --exit-status
```

Verify that all three jobs pass before merging.

## Commit & Pull Request Guidelines

Use feature branches and squash merging into `main`. Keep `main` stable and maintain a linear commit history. Do not create merge commits.

All commits must follow Conventional Commits with an optional scope:

- `feat: add new functionality`
- `fix: resolve incorrect behavior`
- `refactor: simplify implementation`
- `docs: update documentation`
- `test: add regression tests`
- `chore: update dependencies`

Commits on feature branches should contain a title only.

Squash commits on `main` may include a body, separated from the title by a blank line. Use the body to explain the motivation, significant implementation decisions, or breaking changes when they are not apparent from the title. Use bullet points where appropriate.

Avoid redundant descriptions and unnecessary implementation details. Each squash commit should represent a coherent, self-contained change.

Keep commits focused and review changes before staging. Pull requests should describe behavior changes, link relevant issues, and report build and test results. Delete feature branches after merging.
