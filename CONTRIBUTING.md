# Contributing to inventory-headroom

Thanks for your interest in contributing! This document outlines the process for
getting a development environment running, the style and quality expectations,
and how to submit changes.

## Development setup

This project targets **Python 3.11+**. We recommend developing in a virtual
environment:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install pytest
```

The implementation itself uses only the Python standard library. `pytest` is
the sole test dependency.

## Quality checks

Before opening a pull request, please run all of the following from the repo
root:

```bash
python -m compileall -q headroom.py demo.py
python -m pytest -q
```

CI runs the test suite with Python 3.12 on Linux; your pull request should pass
locally before pushing.

## Commit messages

We follow [Conventional Commits](https://www.conventionalcommits.org/). Common
types:

- `feat:` — new feature
- `fix:` — bug fix
- `docs:` — documentation only
- `test:` — test-only change
- `refactor:` — code restructure without behavior change
- `chore:` — tooling, build, or housekeeping

Example:

```
feat(headroom): add reduce_only short-circuit for flat positions
```

## Developer Certificate of Origin (DCO)

All contributions must be signed off under the
[Developer Certificate of Origin 1.1](https://developercertificate.org/). This
is a lightweight attestation that you have the right to submit the code under
the project's license.

Add a `Signed-off-by` line to each commit:

```bash
git commit -s -m "feat: add X"
```

This appends a trailer like:

```
Signed-off-by: Your Name <you@example.com>
```

Commits without a DCO sign-off will be asked to amend before merge.

## Pull requests

1. Fork the repo and branch from `main`.
2. Keep changes focused — one logical change per PR.
3. Add or update tests for any behavior change.
4. Document user-visible behavior changes in the pull request and relevant
   reference documentation.
5. Ensure CI is green.

## Reporting issues

Please use the GitHub issue templates for bug reports and feature requests. For
security-sensitive reports, see [`SECURITY.md`](SECURITY.md) instead of filing a
public issue.
