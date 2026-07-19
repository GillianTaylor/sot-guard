# Security Policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately via GitHub's **Report a vulnerability**
button (Security → Advisories) rather than opening a public issue. We aim to acknowledge
reports within a few days.

## Scope and design

SoT Guard is **read-only by design** — the engine never writes to the Source of Truth, and the
NetBox connector uses only read operations. Please use a **read-only API token**; NetBox tokens
also carry a `write_enabled` flag you can set to false for defence in depth.

The evaluation path is **deterministic and contains no LLM**. The one place arbitrary code runs
is the `custom` check, which imports a function you point it at — treat your rule files as
trusted code, exactly as you would any script in your repository.

Do not commit API tokens or credentials to your rules repository; pass them via the
`NETBOX_URL` / `NETBOX_TOKEN` environment variables or CI secrets.
