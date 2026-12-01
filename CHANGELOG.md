# Changelog

All notable changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project follows
[Semantic Versioning](https://semver.org/) (while `0.x`, a breaking change bumps the minor
version).

## [Unreleased]

## [0.2.0] - 2026-12-01

### Added

- The README says why graftkit exists: one reviewed core and standard for routine operations,
  built for agents, with skills distributed like code.

### Changed

- **Breaking:** requires cli-interview-kit 0.3, whose `Interview.document` takes `annotations`
  and whose `Interaction` requires `declared`; graftkit re-exports both. Each command's interview
  in `describe --json` now carries its annotations, including its agent policy.

### Fixed

- The API reference lists the fields of `Repo`, `Extension` and `Result` again, rendered from
  their `Field` descriptions.
- The PyPI badges in the README render (shields.io had cached a "not found" from before 0.1.0).

## [0.1.0] - 2026-12-01

First release.

### Added

- `graftkit`: a root-aware launcher that finds the nearest `graftkit.toml` and runs the version
  it pins, from PyPI (`[cli] core`) or the repository's own environment (`[cli] extension`).
- Core commands: `init`, `doctor`, `describe` (`--json` for agents), `extension new` and
  `extension check`, and `skills` (`status`, `sync`, `update`, `add`, `remove`, `vendors`,
  `validate`, `new`, `review`, `promote`).
- Extensions: `Extension` and `Extension.from_package`, entry points in the
  `graftkit.extensions` group, and a mechanical command standard.
- Agent skills for every harness from three origins: the content repository (shared skills and
  bundles), allow-listed vendors, and the repository's own; pinned in `graftkit.lock` and
  verified by commit and content hash.
- Agent policy: a command declares `annotations={"graftkit.agent": "run"}` when an agent may
  run it itself; anything else is `hand-off`. `describe --json` reports it, conformance
  rejects unknown values, and `skills sync` generates a `graftkit` skill listing the root's
  commands with their policies (recorded under `generated` in `graftkit.lock`).
- `graftkit.testing` and a pytest plugin (`graftkit_root`, `graftkit_run`, `fake_github`).
