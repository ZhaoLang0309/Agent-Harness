# Security policy

For a private vulnerability report, use the repository's Security tab if its
private report form is available. Otherwise contact the maintainer through an
existing private channel and ask for a secure way to share the details.

Include the affected commit or package version, operating system, impact, and
reproduction steps using synthetic data. Redact API keys, launch URLs with
tokens, private documents, session histories and business records. Keep
sensitive details out of public issues and pull requests.

The current deployment boundary is a single trusted desktop user, a local
workspace and a loopback UI service. See the
[production readiness guide](docs/production-readiness.md) for data and tool
execution boundaries. Versioned patch support begins with a published release.
