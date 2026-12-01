# Security

graftkit never reads, stores or prints a credential. It reaches GitHub only through the GitHub
CLI (`gh api`, and `git` with `gh` for pull requests), so authentication is whatever `gh auth
login` set up. It runs the graftkit version a repository pins (`uvx graftkit==X.Y.Z`) or the
repository's own environment (`uv run`), and runs a repository's extension code there. Vendor
skills are installed only from an allow-list, and bundled ones only when their commit and content
hash match what the content release reviewed; a skill is files for an agent to read, and
graftkit never executes them. `skills sync --check` works offline.

## Reporting a vulnerability

Please report vulnerabilities **privately** through GitHub: open the repository's
[Security tab](https://github.com/Northbridge-Capital/graftkit/security) and choose
"Report a vulnerability". Do not open a public issue. Include the affected version and steps to
reproduce, and never include real credentials or data.

## Supported versions

Only the latest release receives fixes while the project is `0.x`.

## Supply chain

Releases are built and published by GitHub Actions through PyPI trusted publishing, with no
stored token, and carry PyPI's build attestations. Workflow actions are pinned to commit SHAs and
the workflows are audited by `zizmor` on every pull request.
