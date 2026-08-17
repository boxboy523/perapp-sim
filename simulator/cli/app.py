"""Simulator command-line entry point."""

from pathlib import Path
from typing import Annotated

import typer

from simulator.workload import preprocess_lsapp

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """Run per-application memory reclaim simulations."""


@app.command()
def run(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
) -> None:
    """Run all configured policies on one shared workload."""
    from simulator.runner import run_experiment

    output = run_experiment(config)
    typer.echo(output)


@app.command()
def preprocess(
    input_path: Annotated[Path, typer.Option("--input", exists=True, readable=True)],
    output: Annotated[Path, typer.Option("--output")],
    event_type: Annotated[
        list[str] | None,
        typer.Option("--event-type", help="LSApp event type to treat as a launch."),
    ] = None,
) -> None:
    """Normalize raw LSApp CSV data into one file per user."""
    for path in preprocess_lsapp(input_path, output, tuple(event_type or ["Opened"])):
        typer.echo(path)


@app.command()
def compare(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
) -> None:
    """Run every policy enabled in a configuration."""
    from simulator.runner import run_experiment

    typer.echo(run_experiment(config))


@app.command("users")
def users_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    events: Annotated[int, typer.Option("--events", min=1)] = 500,
    limit: Annotated[int | None, typer.Option("--limit", min=1)] = None,
    workers: Annotated[int, typer.Option("--workers", min=1)] = 1,
) -> None:
    """Run independent LSApp users and aggregate online-policy winners."""
    from simulator.multi_user import run_all_users

    def report(index: int, total: int, user_id: str) -> None:
        typer.echo(f"[{index}/{total}] user {user_id}", err=True)

    typer.echo(
        run_all_users(
            config,
            max_events=events,
            limit=limit,
            workers=workers,
            progress=report,
        )
    )


@app.command("batch")
def batch_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    workers: Annotated[int, typer.Option("--workers", min=1)] = 1,
) -> None:
    """Run a Cartesian parameter sweep."""
    from simulator.batch import run_batch

    def report(index: int, total: int, run_id: str) -> None:
        typer.echo(f"[{index}/{total}] {run_id}", err=True)

    typer.echo(run_batch(config, workers=workers, progress=report))


@app.command()
def summarize(output_directory: Path) -> None:
    """Combine metrics from all runs below an experiment directory."""
    from simulator.batch import summarize_runs

    for path in summarize_runs(output_directory):
        typer.echo(path)


if __name__ == "__main__":
    app()
