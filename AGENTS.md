# Repository Guidelines

## Coding Style & Naming Conventions

Follow the repository's existing coding style, naming conventions, and formatting configuration. Keep code readable, maintainable, and consistent with the surrounding implementation.

## Change Scope

Keep changes focused on the requested task. Avoid unrelated refactoring, unnecessary abstractions, and new dependencies unless justified.

## Error Handling

Handle expected operational failures and invalid user input explicitly. Distinguish recoverable errors from programming bugs and violated internal invariants. Do not silently suppress errors.

## Testing Guidelines

Add or update tests for changed behavior, including relevant edge cases and failure paths. Run the relevant tests and formatting checks before submitting changes.

Live integration tests may be unavailable without a running KSP instance and kRPC server. In that case, test the affected behavior without kRPC where possible and use mocks for calls that require it.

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
