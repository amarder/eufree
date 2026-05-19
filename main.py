from __future__ import annotations

import asyncio
from typing import Annotated

import typer
from rich.box import ROUNDED
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from eufree.scanner import monitor as _monitor

app = typer.Typer()
console = Console()


@app.command()
def main(
    timeout: Annotated[
        float,
        typer.Option("-t", "--timeout", help="Max seconds to wait for the scale."),
    ] = 30.0,
    log_file: Annotated[
        str | None,
        typer.Option("-l", "--log-file", help="Path to JSON-lines log file."),
    ] = "eufree_log.jsonl",
    verbose: Annotated[
        bool,
        typer.Option("-v", "--verbose", help="Print raw notification bytes."),
    ] = False,
) -> None:
    readings: list[dict] = []
    last_status: str = "Starting…"

    with Live(
        Text(last_status, style="bold cyan"),
        console=console,
        refresh_per_second=10,
        transient=True,
    ) as live:

        def on_status(msg: str) -> None:
            nonlocal last_status
            last_status = msg
            live.update(Text(msg, style="bold cyan"))

        def on_reading(r: dict) -> None:
            readings.append(r)
            w = r["weight_kg"]
            if r["status"] == "final":
                live.update(Text(f"Final: {w:.1f} kg", style="bold green"))
            else:
                live.update(Text(f"Settling: {w:.1f} kg", style="bold yellow"))

        async def _run() -> None:
            await _monitor(timeout, log_file, verbose, on_reading, on_status)

        try:
            asyncio.run(_run())
        except SystemExit as e:
            console.print()
            code = e.code if isinstance(e.code, int) else 1
            _print_error(code, last_status)
            raise
        except KeyboardInterrupt:
            console.print("\n[yellow]Interrupted.[/yellow]")
            raise SystemExit(0)

    console.print()
    _print_result(readings)
    console.print()


def _print_error(code: int, last_status: str) -> None:
    messages = {
        1: "Bluetooth scan failed.",
        2: "No Eufy scale found within timeout.",
        3: "Connection failed.",
        4: "No weight reading received.",
        5: "No notify-capable characteristics found on device.",
    }
    headline = messages.get(code, f"Error (code {code}).")
    text = f"[red bold]{headline}[/red bold]"
    if last_status != headline:
        text += f"\n[dim]{last_status}[/dim]"
    console.print(Panel(text, border_style="red"))


def _print_result(readings: list[dict]) -> None:
    final_readings = [r for r in readings if r["status"] == "final"]
    if final_readings:
        r = final_readings[-1]
        console.print(f"{r['weight_kg']:.1f} kg")
    elif readings:
        r = readings[-1]
        console.print(
            Panel(
                f"[yellow]Last reading: {r['weight_kg']:.1f} kg — {r['status']}[/yellow]",
                border_style="yellow",
            )
        )
    else:
        console.print(
            Panel("[red]No weight data received.[/red]", border_style="red")
        )


if __name__ == "__main__":
    app()
