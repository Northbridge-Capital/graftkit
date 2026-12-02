---
orphan: true
---

# Plan: commands an agent finds cheaply and gets right the first time

> **Status: built in 0.4.0 (with cli-interview-kit 0.4.0); kept as the decision record.**

## Goal

A repository's CLI is custom, so no model was trained on it. An agent pays twice to use one: in
context, to learn what the commands are, and in retries, to get a command line right. Anthropic's
MCP-CLI experiment
([claude-code#12836](https://github.com/anthropics/claude-code/issues/12836#issuecomment-3629052941))
makes the same case for MCP: give the model minimal metadata up front, the details of one tool
only when it needs them, and run the call through Bash so large output can go to a file or `jq`.

graftkit already has that shape: a skill of one line per command, `<command> --questions` for
one command's details (renamed `--describe` here), `run`/`hand-off` per command, and `--json` output. This plan closes the
gaps so that, for any repository's commands:

- **Discovering is cheap:** the index is small, and one command's details cost a few hundred
  tokens, never the whole catalogue.
- **The first try is right:** every command shows a correct, runnable example.
- **A wrong try teaches the fix:** a usage error names the closest flag and shows the examples.
- **It stays that way:** examples are checked against the real parser, and the command standard
  requires one for every command an agent runs.

## Non-goals

- An MCP server. The CLI is the interface; this makes it cheaper, not a second one.
- A search command over commands. An index of one line per command stays small for any
  realistic repository; search is added only if one ever does not.
- Shell completion. It helps people, not agents.
- Generated examples. Examples are written by the command's author and checked by tests.

## Today, measured

| What an agent reads | Size | Problem |
|---|---|---|
| The generated `graftkit` skill | 3.8 KB, one table row per command | None for the index. Step 3 points to `describe --json` for flags. |
| `graftkit describe --json` | 30 KB (about 8k tokens) | Every command at once: the cost MCP-CLI avoids. |
| `<command> --questions` | One command's questions, consents and options | Exists for every command, but the skill only sends agents there for commands that ask questions. No examples. |
| A usage error | argparse's usage line and message | No suggestion, no example, no pointer to the details. |

## Design

### 1. One command's details: `--questions` becomes `--describe` (cli-interview-kit)

`--questions` already prints one command's questions, consents and options as JSON for any
command. It is renamed `--describe` and becomes **the** per-command detail, not a second
`describe <command>`:

- The name says what it is for every command, including those that ask no questions.
- **A plain rename, no alias:** the kit is `0.x`, so it is a breaking change in 0.4.0, listed
  under Changed. Repositories pinned to an older graftkit keep their older skill and flag; a
  repository moving its pin regenerates its skill with `skills sync`.
- It gains the command's `examples` (below) and its one-line `help`, so the document's
  `version` bumps. The document's `procedure` and every mention in both repositories follow.
- graftkit's generated skill says: for any command, run `graftkit <command> --describe`
  first. It stops pointing agents to `describe --json`, which stays for tools that want
  everything, such as `org map`.

### 2. Examples (cli-interview-kit)

`Command.examples: tuple[Example, ...]`, each an `Example(argv, says)`:

- `argv`: the arguments after the program and command name, as a tuple of strings.
- `says`: one sentence on what it does, at most 80 characters.

They appear in `--help` (an "Examples" section), in `--describe`, and through graftkit in
`describe --json`. The generated skill's index stays one line per command without examples:
an agent reads a command's examples with `--describe` when it needs that command.

**They cannot go stale:** the kit's `App` validates every example against the command's real
parser when the app is built: an unknown flag, a missing required value or a wrong choice is
a `DeclarationError`, as other declaration mistakes already are. So an example that no longer
parses fails every test that builds the app, without running the command.

### 3. Usage errors that teach (cli-interview-kit)

On a usage error (exit 2) the kit prints, in order:

1. The message, as today.
2. **Did you mean:** for an unknown flag or subcommand, the closest declared one
   (`difflib`, one suggestion at most, only above a similarity cut-off).
3. **The command's examples**, at most two.
4. **The pointer:** "Run `<prog> <command> --describe` for every option."

All on stderr, plain text, one line each, so an agent reads them in one tool result.
Python 3.14's `suggest_on_error` does part of step 2 only on 3.14; the kit supports 3.11, so it
does this itself, once, for every version.

### 4. An example for every command an agent runs (graftkit)

The command standard (`graftkit extension check`, and the core's own tests) requires at least
one example on every command whose agent policy is `run`. A `hand-off` command is run by a
person, who reads `--help`; an example there is optional. The `extension new` scaffold ships
its example command with an example.

No size budgets: the index stays one line per command by construction, and `--describe` is
one command's own declaration.

### 5. Later: measure first-try success

A small evaluation, not part of CI: a sample extension, a list of tasks, an agent given only the
generated skill, counting how many tasks succeed on the first command line. Run before and after
this work; the result goes in the README's Why. Planned only after pull requests 1–4 merge.

## Code requirements

Every pull request follows the org code rules, as each repository's `CONTRIBUTING.md` states
them. The ones this work touches most:

**Design**

1. **Root cause:** restructure the problem; never wrap or shim a symptom.
2. **Lean:** no dead code, no options kept "just in case"; an option with one value is a constant.
3. **Single source of truth:** examples are declared once on the command and rendered into
   `--help`, `--describe` and `describe --json`; `--describe` is the one per-command detail.
4. **Reuse without speculation:** no hooks or parameters without a consumer.
5. **Docs move with the code:** in the same pull request, with trade-offs recorded at the site.

**Structure**

- Kit: `Example` lives next to `Command` in `command.py`; validation against the parser in
  `app.py` where the parser is built; the usage-error rendering in `_help.py`.
- graftkit: the example requirement in `_core/conformance.py`; the skill text in
  `_core/skills/generate.py`; no new modules unless a concept is new.
- Tests mirror the source in both repositories.

**Models and types**

- `Example` is a `FrozenModel` (frozen, `extra="forbid"`); every field has
  `Field(description=...)`; changes go through `replaced()`; no dataclasses.
- `mypy --strict` passes; no `cast`.

**Docstrings and comments** (enforced by each repository's `tests/test_docstrings.py`)

- Private names: one line, imperative, ending with a period, at most 100 characters.
- Public names (`Example`, `Command.examples`): summary, at most 3 lines of description, then
  the NumPy sections in order.
- Module docstrings: a summary and at most 2 lines. No types in docstrings.
- Comments are one line, only for something obscure; a comment that restates the code is
  deleted.

**Tests**

- A behaviour change comes with a test that pins it, in the same commit.
- Snapshots (the `--describe` document, `describe --json`, the generated skill) change only on
  purpose and are reviewed like code.
- Every new requirement row in `docs/requirements.md` names its test (checked by
  `tests/test_requirements.py` in graftkit).

**Docs, per pull request**

`docs/requirements.md`, `docs/design.md`, the README where users see the change, and
CHANGELOG `[Unreleased]` for every user-facing change. The kit's `--describe` document format is
public: its version bump and new field are listed under Changed.

## Pull requests

| # | Repository | Theme | Contents |
|---|---|---|---|
| 1 | cli-interview-kit | feat!: `--describe` and examples | rename `--questions` to `--describe`; `Example`, `Command.examples`, validation against the parser, `--help` section, document field and version bump |
| 2 | cli-interview-kit | feat: usage errors that teach | did-you-mean, examples and the `--describe` pointer on exit 2 |
| 3 | cli-interview-kit | release 0.4.0 | |
| 4 | graftkit | feat: `--describe` and examples for every core command | depend on kit 0.4; an example per `run` command; the skill points to `<command> --describe`; `describe --json` carries examples |
| 5 | graftkit | feat: examples in the command standard | `extension check` and core tests require an example per `run` command; the scaffold ships one |
| 6 | graftkit | release 0.4.0 | then northbridge-skills moves to core 0.4.0 |
| 7 | graftkit | (later) first-try evaluation | only after 1–6, and only on the user's go |

## Decisions

Taken with the user on 2026-12-02:

1. **Per-command details:** `--questions` is renamed `--describe`, with no alias (the kit is
   `0.x`; pins protect older repositories).
2. **Example shape:** `argv` as a tuple of strings: no quoting rules, validated directly by the
   parser, the same on every OS.
3. **The skill:** no examples in the index; an agent reads them with `<command> --describe`.
4. **Budgets:** none; the index is one line per command by construction.
5. **Required examples:** on every `run` command; optional on `hand-off` commands.
