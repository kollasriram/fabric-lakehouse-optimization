#!/usr/bin/env python3

import json
import re
import sys
from pathlib import Path


NOTEBOOKS = (
    Path("Lakehouse_Table_Health_Assessment.ipynb"),
    Path("Lakehouse_Table_Workload_Assessment.ipynb"),
)
UUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-"
    r"[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}\b"
)
JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\b")


def main() -> int:
    errors: list[str] = []
    concrete_uuids: set[str] = set()

    for notebook_path in NOTEBOOKS:
        notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
        for index, cell in enumerate(notebook.get("cells", [])):
            source = "".join(cell.get("source", []))
            if cell.get("cell_type") == "code":
                if cell.get("outputs"):
                    errors.append(
                        f"{notebook_path} cell {index}: notebook output is not empty"
                    )
                if cell.get("execution_count") is not None:
                    errors.append(
                        f"{notebook_path} cell {index}: execution_count must be null"
                    )

            if JWT.search(source):
                errors.append(f"{notebook_path} cell {index}: possible JWT/token")
            concrete_uuids.update(UUID.findall(source))

    if concrete_uuids:
        errors.append(
            "notebook contains concrete UUIDs: "
            + ", ".join(sorted(concrete_uuids))
        )

    if errors:
        print("\n".join(f"ERROR: {error}" for error in errors), file=sys.stderr)
        return 1

    print("Public notebook validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
