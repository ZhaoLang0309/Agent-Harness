# Contributing

Describe the user-facing behavior, affected platform and expected result in the
issue or pull request. Keep behavioral changes and their verification together.
For vulnerabilities, follow the [security policy](SECURITY.md).

```sh
uv sync --locked --extra ui --extra rag
uv run --locked --extra ui --extra rag python -m unittest discover -s tests
```

Use scripted providers and disposable workspaces for reproducible tests. Use
synthetic documents and business records that can be redistributed. Include the
relevant platform or browser checks when changing a UI path. The
[distribution guide](docs/cli-release.md) describes the source archive, wheel
and macOS builds. Document user-visible behavior and any upgrade or recovery
steps in the same pull request.
