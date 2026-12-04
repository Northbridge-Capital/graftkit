---
orphan: true
---

# Plan: an extension without a name

> **Status: built in 0.5.0; kept as the decision record.**

## Goal

A repository that adds commands to graftkit names its extension twice: as the entry point key in
`pyproject.toml` and as `[cli] extension` in `graftkit.toml`. The Python code names it a third
time, in `Extension.from_package("name", ...)`, and graftkit refuses the root unless all three
agree. The name decides nothing a reader cares about: the commands sit directly under `graftkit`
(`graftkit build`, never `graftkit <name> build`). After this change:

- **No name to choose:** `extension new` asks only for the package. The entry point is named after
  the project, and graftkit shows the project's name in `doctor`, `describe` and errors.
- **One declaration:** the entry point in the root's own `pyproject.toml` is the only thing that
  makes a root an extension root. `graftkit.toml` keeps what only it can say: a core pin for a
  root without an extension, settings and skills.
- **The right extension:** graftkit loads the extension the root's project declares, never
  another one that happens to be installed in the same environment.

## Non-goals

- Moving `graftkit.toml` into `pyproject.toml` (decided: keep `graftkit.toml`; repositories
  without a Python project need it).
- More than one extension per repository.
- Changing the command standard, the launcher's `uv run --project` delegation, or core pins.

## Today

- `[cli]` takes exactly one of `extension` and `core` (`config.py`).
- The launcher delegates to `uv run --project <root> --frozen graftkit` when `[cli] extension`
  is set (`launcher.py`).
- `load_extension(name)` picks the entry point by name from every distribution installed in the
  environment, and refuses an `Extension` whose `name` differs (`extension.py`).
- `doctor`, `describe` and the app's errors show `Extension.name`.
- `extension new` asks for a name and a package, registers the entry point under that name and
  writes `[cli] extension` into `graftkit.toml`.

## Design

### 1. The declaration is the root's `pyproject.toml`

A root is an extension root when its own `pyproject.toml` has exactly one entry point in
`[project.entry-points."graftkit.extensions"]`. `Repo.load` reads it with one TOML parse and no
import, so the launcher can decide to delegate cheaply:

```toml
[project]
name = "databricks"

[project.entry-points."graftkit.extensions"]
databricks = "cli.extension:EXTENSION"
```

- The key is not read: `extension new` sets it to the project's name, but any key works.
- Two or more entry points in the group is an error: a repository has one extension.
- Entry points without a `[project].name` is an error: the project names the extension.

### 2. Loading: the declared target, not any installed one

Inside the root's environment, graftkit imports the declared target (`cli.extension:EXTENSION`)
directly, through `importlib.metadata.EntryPoint(...).load()`. It does not search installed
distributions, so another package's extension can never stand in, and a stale install cannot
disagree with `pyproject.toml`. An import failure teaches: run `uv sync`.

Alternatives considered:

- **Look the entry point up in the project's installed metadata.** It matches how entry points
  are usually read, but needs the distribution installed and in step with `pyproject.toml`, and
  adds a second source of truth for no gain: graftkit has the root's `pyproject.toml` in hand.
- **Any single installed extension.** Breaks as soon as a dependency ships its own.

### 3. `Extension` has no name

`Extension.from_package(package)` takes only the commands package; `Extension(commands=...)`
needs no name. The name shown is the root's project name (`Repo.extension.project`). An
extension injected in a test on a root without a declaration is shown as `extension`.

### 4. `graftkit.toml`

- `[cli] core` stays the pin for a root without an extension, and stays refused next to an
  extension: an extension root's core is its own `graftkit` dependency, locked in `uv.lock`.
- `[cli] extension` is refused with a message that says it is gone and what replaces it, so a
  repository moving to 0.5.0 learns the migration from the error.
- A root with neither a pin nor an extension still loads, so tests can build roots without a
  `pyproject.toml`; the context records the missing pin as a problem, which every run prints
  and `doctor` fails on.

### 5. `extension new`

- Asks only for the package; the project name comes from `pyproject.toml`.
- Registers `<project name> = "<package>.graftkit:EXTENSION"` and removes any `[cli] core` pin
  from `graftkit.toml`.

### 6. Layout

The scaffold puts the commands in `<package>/graftkit/{commands,workflows}`, which suits a
library package: the domain code stays apart from the CLI. A package that is only a CLI can put
`commands/` and `workflows/` straight in the package; `Extension.from_package` needs only the
commands package's dotted name. Nothing in graftkit assumes the `graftkit/` folder; the docs say
so.

## graftkit changes

`config.py`, `root.py`, `extension.py`, `context.py`, `launcher.py`, `app.py`, `doctor` and
`describe` workflows, `conformance.py`, `extension new` and its templates, `graftkit.testing`,
docs (design, extending, requirements), CHANGELOG, and the tests and scenarios that build
extension roots.

## Code requirements

The org code rules apply. The ones this change touches most:

- **Root cause:** remove the name, do not alias or default it; no compatibility path beyond the
  refusal that teaches the migration.
- **Single source of truth:** the root's `pyproject.toml` declares the extension; nothing repeats
  it.
- **Models:** frozen, `extra="forbid"`, every field with `Field(description=...)`.
- **Tests:** each behaviour change comes with a test in the same commit; requirement rows name
  their tests.

## Migration for an extension repository

1. Delete `[cli] extension = "..."` from `graftkit.toml` (an empty `[cli]` table may go too).
2. Change `Extension.from_package("name", f"{__name__}.commands")` to
   `Extension.from_package(f"{__name__}.commands")`.
3. Move the `graftkit` dependency to `~=0.5.0` and run `uv lock`.
4. In tests, drop the `[cli] extension` line from the roots they build.

## Pull requests

| # | Repository | Theme | Contents |
|---|---|---|---|
| 1 | graftkit | feat!: an extension without a name | this plan and the design above |
| 2 | graftkit | release 0.5.0 | after the user's go; PyPI approval is the user's |
| 3 | databricks | build: graftkit 0.5 | the migration above; flatten `src/cli/graftkit/` into `src/cli/` |

## Open questions

Surfaced by the databricks port, not built here:

1. **Re-exports:** should graftkit re-export `Interaction`, `ChoiceSource` and `App` from
   cli-interview-kit? The databricks extension imports them, so it depends on the kit without
   pinning it.
2. **`Question.replaced()`:** should cli-interview-kit give its models `replaced()`, so an
   extension can derive a question from a shared one without `model_copy`?

## Decisions

Taken with the user on 2026-12-04:

1. **`graftkit.toml` stays;** it is not moved into `pyproject.toml`.
2. **No extension name:** the root's `pyproject.toml` entry point declares the extension; the
   project's name is shown.
