from __future__ import annotations

import asyncio
import sys
from typing import Annotated

import typer

from eufree.scanner import monitor as _monitor

app = typer.Typer()


@app.command()
def main(
    timeout: Annotated[
        float, typer.Option("-t", "--timeout", help="Max seconds to wait for the scale.")
    ] = 30.0,
    log_file: Annotated[
        str | None,
        typer.Option("-l", "--log-file", help="Path to JSON-lines log file."),
    ] = "eufree_log.jsonl",
    verbose: Annotated[
        bool, typer.Option("-v", "--verbose", help="Print raw notification bytes."),
    ] = False,
) -> None:

    print("eufree — Eufy BodySense Smart Scale reader", file=sys.stderr)
    print("=" * 46, file=sys.stderr)

    def _on_reading(r: dict) -> None:
        weight = r["weight_kg"]
        status = r["status"]

        if status == "final":
            print(f"\n  Final: {weight:.1f} kg")
        else:
            print(f"  {status}: {weight:.1f} kg")

    try:
        asyncio.run(_monitor(timeout, log_file, verbose, _on_reading))
    except SystemExit:
        raise
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        raise SystemExit(0)


if __name__ == "__main__":
    app()
