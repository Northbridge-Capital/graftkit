# Writing an extension

An extension adds a repository's own commands to `graftkit`. Every extension has the same
shape, so a command in one repository looks like a command in any other, and the core is built
the same way.

## Quick start

In a repository with a `graftkit.toml` and a Python project (`pyproject.toml`):

```bash
graftkit extension new        # asks for the name and package; --yes takes the defaults
uv sync
graftkit hello --name Ada     # the example command
uv run pytest tests/graftkit  # its test and the conformance test
```

`extension new` creates the layout below, registers the entry point, adds `graftkit~=<running version>` as a
dev dependency, and sets `[cli] extension` in `graftkit.toml`.

## Layout

```
src/<package>/graftkit/
  __init__.py            EXTENSION = Extension.from_package("<name>", f"{__name__}.commands")
  commands/
    hello.py             def command(repo: Repo) -> Command      one command per module
    _shared.py           helpers: modules starting with _ are not commands
  workflows/
    hello.py             what the command does, with no command-line concerns
tests/graftkit/
  test_hello_command.py
  test_graftkit_conformance.py
```

```toml
# pyproject.toml
[project.entry-points."graftkit.extensions"]
acme-tools = "acme_tools.graftkit:EXTENSION"   # <name> = "<package>.graftkit:EXTENSION"
```

- **Commands declare; workflows do.** A command module holds the `Command` declaration: help,
  options, interview questions, consents. It hands the answers to a workflow function. Workflows
  take plain values and are tested without the CLI.
- **The root is given, never computed.** `command(repo)` receives the `Repo`: `repo.root` and the
  validated `repo.config`.
- **Prompts are questions.** Anything a command asks is an interview `Question` with a flag, so
  every command also runs unattended (`--yes`) and from an AI agent (`--questions`).
- **Errors are `CliError`.** Raise it with a message that says what to do; the CLI prints it and
  exits 1. Anything else is a bug and prints a pointer to `--debug`.
- **Output goes through `invocation.console`.** `print` for results, `info`, `success`,
  `warning` and `error` for status lines on stderr.

## The command standard

Checked by `graftkit extension check`, by `graftkit doctor`, and by the conformance test
in every extension:

- Names are lowercase words joined by single hyphens. A module `deploy_bundle.py` defines the
  command `deploy-bundle`.
- Top-level names avoid the core's: `init`, `skills`, `doctor`, `describe`, `extension`, `help`.
- Every help text (commands, options, questions) is one sentence: it starts with a capital
  letter or a backtick, ends with a period, and fits in 80 characters.

## Testing

`graftkit` ships a pytest plugin, active wherever it is installed:

| Fixture | Gives |
|---|---|
| `graftkit_root(config)` | a temporary root holding that `graftkit.toml` |
| `graftkit_run(root, *args, extension=...)` | runs the CLI in-process; returns `Result(code, out, err)` |
| `fake_github` | a fresh in-memory GitHub; pass it as `graftkit_run(..., github=fake_github)` |

`assert_conformant(EXTENSION, root)` fails with every violation of the standard. Pass
`extension=EXTENSION` to `graftkit_run` to test commands before the package is installed.

## The public API

Import only from `graftkit` (`Extension`, `Repo`, `Command`, `Option`, `Interview`,
`Question`, `Consent`, `Invocation`, `Console`, `CliError`, `non_empty`, `when`) and
`graftkit.testing`. Everything else is internal. The public API follows semantic
versioning; while the version is `0.x`, a breaking change bumps the minor version and is listed
in the changelog.

## GitHub access

The CLI reaches GitHub only through the GitHub CLI (`gh api`), and never reads or stores a token.
On a workstation, `gh auth login` once; in CI, set `GH_TOKEN`. `graftkit doctor` checks that
`gh` is installed and logged in.
