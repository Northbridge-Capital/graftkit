---
orphan: true
---

# Plan: the `org` command group

> **Status: proposal, not built.** For review before any code is written.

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

```python
class RepositoryEntry(FrozenModel):
    name: str = Field(description="The repository, without the organisation.")
    description: str = Field(description="GitHub's description of it.")
    topics: tuple[str, ...] = Field(description="Its GitHub topics.")
    permission: Permission = Field(description="The person's access to it.")
    commit: str = Field(description="The default branch's head the entry was read at.")
    for_agents: str | None = Field(description="The README's For agents section, if any.")
    commands: tuple[CommandEntry, ...] = Field(description="Its graftkit commands, if a root.")

class OrgMap(FrozenModel):
    organisation: str = Field(description="The organisation the map covers.")
    repositories: tuple[RepositoryEntry, ...] = Field(description="Visible repositories.")
```

`Permission` is a `Literal` alias declared once. `CommandEntry` is the existing model from
`workflows/describe.py`, read back from the generated skill, so the command list has one source.

### The `## For agents` README section

A short section with three labelled bullets, so the map can show it as is:

```markdown
## For agents

- **Provides:** what other repositories use from this one.
- **Concepts:** the domain terms it owns.
- **Entry points:** where to start reading or running it.
```

The section is optional. `doctor` warns when a root's README lacks it or its bullets; whether CI
should fail on it is an open decision below.

### Reading it: one GraphQL query per 100 repositories

A new `Fetcher` method returns everything the map needs in one paginated query, via
`gh api graphql`: each repository's metadata, `viewerPermission`, default-branch head, and the
text of `README.md`, `graftkit.toml` and `.agents/skills/graftkit/SKILL.md` at that head.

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

The check reads `viewerPermission` through the same `Fetcher`, and GitHub still enforces every
write.

## Settings

| Setting | Means | Needed by |
|---|---|---|
| `organisation` | the GitHub organisation, e.g. `Northbridge-Capital` | every `org` command |
| `git_name`, `git_email` | the git identity `org clone` sets on each clone | `org clone` (optional) |

They join the existing layers (user config, the root's `[settings]`, `GRAFTKIT_*`); for most
people the user config is the place.

## Agents

When `organisation` is set, the generated `graftkit` skill gains one line: for anything about
another repository, run `graftkit org map --json`, then `graftkit org search`. Agents load the map
only when a task reaches beyond the repository.

## Pull requests

Each with pinning tests, docs moving with the code, merged when green; release 0.3.0 at the end.

1. **Settings and discovery:** `organisation`; `Fetcher.organisation_repositories` in
   `GitHubCLI` and `FakeGitHub`; `org repos`.
2. **The map:** the `For agents` parser, the generated skill read back into `CommandEntry`,
   `org map`, and the line in the generated skill.
3. **Search:** `org search`.
4. **The umbrella folder:** `git_name`/`git_email`; `org clone` and `org sync`.
5. **Role-aware failures** in `skills promote` and `skills update --pr`.
6. **The README convention:** the `doctor` warning; `docs/extending.md` and the README describe
   the section.

## Open decisions

1. **Enforcement of `## For agents`:** a `doctor` warning only (proposed), or a failure in the CI
   check once every repository has one.
2. **Its shape:** three labelled bullets (proposed), or free text.
3. **Names:** one `org` group (proposed), or a separate `context` group for search.
4. **Clone identity:** settings (proposed), or read from the person's `gh` account.
