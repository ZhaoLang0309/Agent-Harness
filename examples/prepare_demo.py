import argparse
from pathlib import Path


FIXTURES: dict[str, dict[str, str]] = {
    "repository": {
        "service.py": (
            "REQUEST_TIMEOUT_SECONDS = 5\n"
            "\n"
            "\n"
            "def request_options():\n"
            "    return {\n"
            '        "timeout": REQUEST_TIMEOUT_SECONDS,\n'
            '        "retries": 0,\n'
            "    }\n"
        ),
        "README.md": (
            "# Sample Service\n"
            "\n"
            "Request timeout: 5 seconds.\n"
            "Retries: 0.\n"
        ),
    },
    "data": {
        "orders.csv": (
            "order_id,region,amount_cents,status\n"
            "1,east,1200,paid\n"
            "2,west,800,paid\n"
            "3,east,500,cancelled\n"
            "4,west,invalid,paid\n"
            "5,east,300,paid\n"
            "6,west,200,paid\n"
        ),
    },
}


def create_demo(kind: str, destination: Path) -> Path:
    """Create a new workspace without overwriting an existing directory."""
    files = FIXTURES[kind]
    destination = destination.expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=False)

    for name, content in files.items():
        (destination / name).write_text(
            content,
            encoding="utf-8",
            newline="\n",
        )

    return destination


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=sorted(FIXTURES))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        destination = create_demo(args.kind, args.output)
    except FileExistsError:
        parser.exit(2, "Output path already exists; choose a new path.\n")
    except OSError as error:
        parser.exit(1, f"Could not create demo workspace: {error}\n")

    print(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())