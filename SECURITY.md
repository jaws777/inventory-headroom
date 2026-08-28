# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| `main`  | Yes       |

Only the current `main` branch is supported until versioned releases are
published.

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities.

Report vulnerabilities privately using **GitHub Security Advisories (private vulnerability reporting)**:

1. Navigate to the repository on GitHub.
2. Open the **Security** tab.
3. Select **Report a vulnerability**.
4. Submit a private advisory with as much detail as possible.

Please include:

- A description of the issue and its potential impact.
- Steps to reproduce, including a minimal proof of concept when possible.
- The affected version(s) and environment (Python version, OS).
- Any suggested mitigation or patch, if available.

## Response Process

- The maintainer will acknowledge the report within a reasonable timeframe.
- A fix will be prepared privately, a patched release published, and the advisory disclosed publicly once users have had a reasonable window to update.
- Credit will be given to reporters who wish to be acknowledged.

## Scope

In scope:

- The `headroom` module and its public API.
- Build and release tooling shipped in this repository.

Out of scope:

- Vulnerabilities in third-party dependencies (please report those upstream).
- Misconfiguration or misuse of the library outside its documented contract.
