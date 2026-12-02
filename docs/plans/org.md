---
orphan: true
---

# Plan: the `org` command group

> **Status: built in 0.3.0; kept as the decision record.** [Design](../design.md) and
> [Requirements](../requirements.md) describe the result.

## Goal

Give people and coding agents context across every repository of an organisation, built on
demand from each person's own GitHub access:

- **Discover** the repositories a person can see, with their permission on each.
- **Map** them: what each repository is for, what it provides, its commands and their agent
  policy, so an agent knows what exists elsewhere without reading every repository.
- **Search** code across the organisation, scoped by the same access.
- **Clone and update** every repository into one folder, with the right git identity.

**Role is GitHub access.** Teams and permissions are managed where they already are (for
Northbridge, Terraform). graftkit asks GitHub what the person may do, reports it, and fails early
with a clear message. It never grants anything and keeps no permission model of its own.

## Non-goals

- A central, published map: it would show every repository to everyone. The map is built per
  person, printed, and never committed.
- Embeddings or a semantic index service. GitHub's code search and the map come first; an index
  is built only if they measurably fall short.
- Use in CI: a CI job sees only its own repository, so organisation commands there would need a
  GitHub App. No CI job needs them yet.
- Hosts other than GitHub. The `Fetcher` seam keeps that open.

## Commands

All are global (no root needed) and need the `organisation` setting. All declare
`graftkit.agent = "run"`: they read, or write only inside a folder the user names.

| Command | Does |
|---|---|
| `graftkit org repos` | Lists the repositories the person can see: name, description, permission, archived. `--json` for agents. |
| `graftkit org map` | Builds the map (below) for every visible, non-archived repository. `--json` for agents. |
| `graftkit org search QUERY` | Searches code through `gh search code --owner ORG`, which returns only what the person can read. `--repo` narrows it; `--limit` caps it. |
| `graftkit org clone [--into DIR]` | Clones every visible, non-archived repository missing from `DIR` (default: the current folder), and sets each clone's git identity from settings. |
| `graftkit org sync [--into DIR]` | Fast-forwards every clean clone in `DIR`; lists the ones it skipped (local changes, diverged). |

One top-level name, `org`, is added to the reserved names (derived from the core's command
modules, so nothing else changes).

## The map

Built from what already exists in each repository at the head of its default branch, so people
write only what has no other source:

| Field | Source |
|---|---|
| name, description, topics, archived | GitHub (set in Terraform for Northbridge) |
| `permission` | GitHub's `viewerPermission`: `READ`, `TRIAGE`, `WRITE`, `MAINTAIN` or `ADMIN` |
| `commit` | the default branch's head |
| `for_agents` | the README's `## For agents` section, verbatim (below) |
| `commands` | the generated `graftkit` skill's command table, if the repository is a root |
| `archived` | always false: the map leaves archived repositories out |

```python
class RepositoryEntry(Repository):  # name, description, topics, permission, archived, commit
    for_agents: str | None = Field(description="The README's For agents section, if any.")
    commands: tuple[SkillCommand, ...] = Field(description="Its graftkit commands, if a root.")


class OrgMap(FrozenModel):
    organisation: str = Field(description="The organisation the map covers.")
    repositories: tuple[RepositoryEntry, ...] = Field(description="Visible repositories.")
```

`Permission` is a `Literal` alias declared once. `Repository` is the metadata model `org repos`
already lists, so the entry derives its fields from it. `SkillCommand` is one row of the generated
skill's command table (`command`, `help`, `agent`, `asks_questions`); `skills/generate.py` writes
the row and reads it back, so the format has one owner and a round-trip test.

*Changed while building (pull request 2):* the plan named `describe`'s `CommandEntry` here, but
the skill's table holds only those four facts, not `CommandEntry`'s origin, options and
interview, so reading it back into that model would have had to invent them. `permission` and
`commit` stay optional as in `Repository`: GitHub may not say, and an empty repository has no
head.

### The `## For agents` README section

Exactly three labelled bullets (decision 2), so the map can show each part and `doctor` can
check them:

```markdown
## For agents

- **Provides:** what other repositories use from this one.
- **Concepts:** the domain terms it owns.
- **Entry points:** where to start reading or running it.
```

The section is optional. `doctor` warns when a root's README lacks it or its bullets; nothing
fails (decision 1).

### Reading it: one GraphQL query per 100 repositories

A new `Fetcher` method returns everything the map needs in one paginated query, via
`gh api graphql`: each repository's metadata, `viewerPermission`, default-branch head, and the
text of `README.md` and `.agents/skills/graftkit/SKILL.md` at that head.

*Changed while building (pull request 2):* `graftkit.toml` is not read, because nothing in the
map comes from it; the generated skill alone shows that a repository is a root. The files are
read with `object(expression: "HEAD:<path>")`, which is null for a missing file, because
`Commit.file(path:)` makes a missing file a GraphQL error (checked against the real API). A
file GitHub returns only in part fails loudly.

```python
class Fetcher(Protocol):
    ...

    def organisation_repositories(self, organisation: str) -> tuple[RepositorySnapshot, ...]:
        """Return every repository of an organisation the caller can read, with its key files."""
```

`FakeGitHub` gains the same method (a public API addition), so the commands are tested in memory
like the skills commands.

**Simple on purpose:** no cache and no parallelism. One query per 100 repositories is a few
seconds for an organisation of this size; a cache keyed by each repository's head is the next
step if `org map` is measurably slow. This is recorded at the site and in `design.md`.

## Role-aware failures

Commands that write to GitHub check the person's permission first and fail with what to do:

- `skills promote` needs `WRITE` on the content repository; with less, it says so and names the
  repository, instead of failing at `git push`.
- `skills update --pr` needs `WRITE` on the current repository.

The check reads `viewerPermission`, and GitHub still enforces every write.

*Changed while building (pull request 5):* the check is in the publisher (`GhPublisher`), not
the `Fetcher`. Both writes already go through it, so one check covers both. It knows the target
in both cases, including the current checkout's repository, which only `gh` resolves
(`gh repo view`). And it runs before any clone, branch or edit. `ADMIN`, `MAINTAIN` and `WRITE`
may propose.

## Settings

| Setting | Means | Needed by |
|---|---|---|
| `organisation` | the GitHub organisation, e.g. `Northbridge-Capital` | every `org` command |
| `git_name`, `git_email` | the git identity `org clone` sets on each clone | `org clone` (optional) |

They join the existing layers (user config, the root's `[settings]`, `GRAFTKIT_*`); for most
people the user config is the place.

## Settings commands

Added with the user on 2026-12-02, so nobody edits TOML by hand to set them. One `config`
group, global (no root needed), every command with agent policy `run`:

| Command | Does |
|---|---|
| `graftkit config` | An interview, one question per setting, derived from the `Settings` model: the field's name, its description as help, the model itself as the validator. A new setting needs no other code. Writes the user config; `--root` writes the root's `[settings]` instead, keeping comments and layout (tomlkit). Each question defaults to the value in the layer being written, so a blank answer or a missing flag changes nothing. |
| `graftkit config show` | Every setting, its value and the layer it came from (default, user, root, environment); `--json` for agents. |
| `graftkit config unset KEY [--in-root]` | Removes a value from that layer. |

`load_settings` returns the layer of each value with the settings, so the layering exists once and
`config show` reads it rather than redoing it. `Settings.require`'s message ends by pointing to
`graftkit config`. Nothing prompts at install or on first run.

A cli-interview-kit command can both run an interview and hold subcommands, so `config` is the
interview itself rather than `config set`. `--in-root` is the interview's first question, a
confirm, so the other questions' defaults can read which layer is written. The modules are
`commands/config.py` and `workflows/settings.py`, apart from `_core/config.py` (`graftkit.toml`).
`init` asks for `content_repository` with the same derived question.

## Agents

The generated `graftkit` skill gains one short section: for anything about another repository,
run `graftkit org map --json`, then `graftkit org search` (added with that command). Agents load
the map only when a task reaches beyond the repository.

*Changed while building (pull request 2):* the section is always there, not only when
`organisation` is set. The setting usually lives in a person's user config, so a skill that
depended on it would differ between their machine and CI, and `skills sync --check` would fail.

## Code requirements

Every pull request follows the org code rules, as `CONTRIBUTING.md` states them. The ones this
work touches most:

**Design**

1. **Root cause:** restructure the problem; never wrap or shim a symptom.
2. **Lean:** no dead code, no options kept "just in case"; an option with one value is a constant.
3. **Single source of truth:** nothing in two places. The map reads the generated skill for
   commands, Terraform-set GitHub metadata for descriptions, and `Permission` is one `Literal`.
4. **Reuse without speculation:** no hooks or parameters without a consumer.
5. **Docs move with the code:** in the same pull request, with trade-offs recorded at the site.

**Structure**

- GitHub access gains a second consumer, so it moves out of `skills/` into a module named for
  what it does: `_core/github.py` (`Fetcher`, `GitHubCLI`, the archive cache), in pull request 1.
- The commands follow the core's own layout: `_core/commands/org.py` declares and renders;
  `_core/workflows/org.py` does the work and returns reports, never prints.
- One name per concept: `organisation` everywhere (setting, field, prose); no `utils.py`.
- Tests mirror the source: `tests/_core/test_github.py`, `tests/_core/workflows/test_org.py`;
  shared builders go in `tests/builders.py`.

**Models and types**

- Every data-holding class is a pydantic model: value objects subclass `FrozenModel`; changes go
  through `replaced()`, never `model_copy(update=...)`; no dataclasses.
- Every field is described in `Field(description=...)`, never in the class docstring.
- `mypy --strict` passes; no `cast`, `Any` only for genuinely dynamic GitHub JSON (narrowed at
  the boundary into the models above); validate what GitHub returns and fail loudly.

**Docstrings and comments** (enforced by `tests/test_docstrings.py`)

- Private names (everything in `graftkit._core`): one line, imperative, ending with a period,
  at most 100 characters, no sections.
- Public names (`graftkit`, `graftkit.testing`, such as the new `FakeGitHub` method): summary,
  at most 3 lines of description, then `Parameters`, `Returns`/`Yields`, `Raises` in that order.
- Module docstrings: a summary and at most 2 lines. No types in docstrings.
- Comments are one line, only for something obscure (a GitHub API quirk, why the code is
  unusual); a comment that restates the code is deleted.

**Commands**

- Each command passes the command standard: lowercase hyphenated names, one-sentence help of at
  most 80 characters, one module per command.
- Each declares its agent policy (`graftkit.agent = "run"`), and every question has a flag, so
  `--questions` and `describe --json` describe it fully.

**Tests**

- A behaviour change comes with a test that pins it, in the same commit, through
  `graftkit.testing.run` with `FakeGitHub`, never a hand-built app or the real `gh`.
- Test our code, not GitHub's or the libraries'.
- The `describe --json` and generated-skill snapshots change only on purpose; regenerate them
  with `UPDATE_SNAPSHOTS=1` and review the diff like code.

**Docs, per pull request**

`docs/requirements.md` (a requirement per behaviour, each naming its test), `docs/design.md`
(modules, decisions, the no-cache trade-off), `docs/settings.md`, `docs/api.rst` for public
names, the README, and `CHANGELOG.md` under `[Unreleased]`.

**Verification and process**

- Before every push, CI's exact commands: `ruff check`, `ruff format --check`, `mypy`,
  `pytest -n 4 --cov --cov-fail-under=95`, the lowest dependencies on Python 3.11, and the
  strict Sphinx build. Say in the pull request what was and was not verified (for example a real
  organisation's GitHub API).
- One branch per pull request from a fresh `origin/main`; commits as `northbridgeops`; no AI
  co-author trailers or "Generated with" footers.
- Merge only when every check passed; rerun a cancelled job rather than merge past it.
- Releases stop at the PyPI gate, with the run's link for the user to approve.

## Pull requests

Each with pinning tests, docs moving with the code, merged when green; release 0.3.0 at the end.

1. **Settings and discovery:** GitHub access moves to `_core/github.py`; `organisation`;
   `Fetcher.organisation_repositories` in `GitHubCLI` and `FakeGitHub`; `org repos`.
2. **The map:** the `For agents` parser, the generated skill read back into `SkillCommand`,
   `org map`, and the line in the generated skill.
3. **Search:** `org search`.
4. **The umbrella folder:** `git_name`/`git_email`; `org clone` and `org sync`.
5. **Role-aware failures** in `skills promote` and `skills update --pr`.
6. **The README convention:** the `doctor` warning; `docs/extending.md` and the README describe
   the section.
7. **Settings commands** (added): `graftkit config`, `config show`, `config unset`; `load_settings`
   records each value's layer; `Settings.require` points to `graftkit config`.

## Decisions

Made with the user on 2026-12-02:

1. **Enforcement of `## For agents`:** `doctor` warns; nothing fails. Tighten later once most
   repositories have the section.
2. **Its shape:** exactly three labelled bullets, `Provides`, `Concepts` and `Entry points`.
3. **Names:** one `org` group, search included (`graftkit org search`).
4. **Clone identity:** the `git_name` and `git_email` settings; when unset, a clone keeps git's
   global identity.
