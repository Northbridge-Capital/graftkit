## What and why

<!-- What does this change, and why? Link the issue it closes. -->

## Checklist

- [ ] `just lint` and `just test` pass
- [ ] README, docstrings, `docs/` and `CHANGELOG.md` (under `[Unreleased]`) are updated
- [ ] If `describe --json` or the generated skill changed: the snapshots are regenerated and reviewed, and `DESCRIBE_FORMAT_VERSION` is raised if a field changed meaning or was removed
- [ ] If a requirement in `docs/requirements.md` changed: it is updated, with the test that verifies it
