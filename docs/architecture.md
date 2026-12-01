# Architecture

```
launcher      find the root, run the version it pins (uv run / uvx), never twice
  └─ app      one cli-interview-kit App: core commands + the root's extension
       ├─ commands/    declarations and rendering only
       └─ workflows/   what commands do; take values, return reports, never print
            ├─ skills/      spec, links, sources, lock, install: the skills engine
            ├─ conformance  the command standard
            └─ settings     organisation values, layered
```

- **Context** is built once per run: the root (`Repo`), its extension, the settings, and the
  GitHub reader. Commands receive it; nothing reads globals. Tests build their own Context with
  a `FakeGitHub` (`graftkit.testing.run(..., github=...)`).
- **The core follows the extension layout.** Core commands are `command(context)` in
  `commands/`, with their logic in `workflows/`, and pass the same conformance checks as
  extensions.
- **Skills engine.** `resolve` turns `[skills.sources]` into exact files and a lock (network, no
  writes); `install` plans and applies changes under the ownership rules; `links` keeps each
  harness's folder in step; `spec` validates; `generate` writes the `graftkit` skill from
  `describe`. `sync --check` uses only the lock, the disk and the root's own commands.
- **GitHub** is read only through `gh api` (`skills/fetch.py`), with archives cached by commit
  SHA. Pull requests (`promote`, `update --pr`) are opened through `git` and `gh`
  (`skills/publish.py`). Both are `Context` fields, so tests pass fakes.
- **Public API** is `graftkit` and `graftkit.testing` (see the [API reference](api.rst)).
