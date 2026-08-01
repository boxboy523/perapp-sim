"""Regenerate the checked-in resolved configuration JSON Schema."""

from pathlib import Path

from simulator.config import resolved_config_schema_json


def main() -> None:
    destination = Path("schemas/resolved-config.schema.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(resolved_config_schema_json(), encoding="utf-8")


if __name__ == "__main__":
    main()
