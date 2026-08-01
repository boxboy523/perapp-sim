"""Simulator command-line entry point."""

from pathlib import Path
from typing import Annotated

import typer

from simulator.batch import run_batch, summarize_runs
from simulator.runner import run_experiment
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
    output = run_experiment(config)
    typer.echo(output)


@app.command()
def preprocess(
    input_path: Annotated[Path, typer.Option("--input", exists=True, readable=True)],
    output: Annotated[Path, typer.Option("--output")],
) -> None:
    """Normalize raw LSApp CSV data into one file per user."""
    for path in preprocess_lsapp(input_path, output):
        typer.echo(path)


@app.command()
def compare(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
) -> None:
    """Run every policy enabled in a configuration."""
    typer.echo(run_experiment(config))


@app.command("batch")
def batch_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
) -> None:
    """Run a Cartesian parameter sweep."""
    typer.echo(run_batch(config))


@app.command()
def summarize(output_directory: Path) -> None:
    """Combine metrics from all runs below an experiment directory."""
    for path in summarize_runs(output_directory):
        typer.echo(path)


if __name__ == "__main__":
    app()
