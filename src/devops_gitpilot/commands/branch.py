import typer

from devops_gitpilot.core.branch_operations import (
    create_branch_operation,
    delete_branch_operation,
    merge_branch_operation,
)
from devops_gitpilot.core.executor import execute_bulk
from devops_gitpilot.core.repositories import (
    parse_repositories,
    parse_repositories_file,
)
from devops_gitpilot.core.results import OperationStatus, summarize_results
from devops_gitpilot.github.api_client import GitHubApiClient

app = typer.Typer(help="Manage repository branches.")


@app.command()
def create(
    owner: str = typer.Option(
        ...,
        help="GitHub organization or user.",
    ),
    repos: str | None = typer.Option(
        None,
        help="Comma-separated repository names.",
    ),
    repos_file: str | None = typer.Option(
        None,
        "--repos-file",
        help="Text file containing one repository name per line.",
    ),
    source: str = typer.Option(
        ...,
        help="Source branch.",
    ),
    target: str = typer.Option(
        ...,
        help="Target branch.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Show what would happen without making changes.",
    ),
) -> None:
    """Create a branch across multiple repositories."""

    if bool(repos) == bool(repos_file):
        raise typer.BadParameter(
            "Provide exactly one of --repos or --repos-file."
        )

    try:
        if repos:
            repositories = parse_repositories(owner, repos)
        else:
            repositories = parse_repositories_file(owner, repos_file)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    with GitHubApiClient() as client:
        operation = create_branch_operation(
            client=client,
            source=source,
            target=target,
            dry_run=dry_run,
        )
        results = execute_bulk(repositories, operation)

    typer.echo("")
    typer.echo("devops-gitpilot - Branch Create")
    typer.echo("------------------------")
    typer.echo(f"Owner:  {owner}")
    typer.echo(f"Source: {source}")
    typer.echo(f"Target: {target}")
    typer.echo("")

    for result in results:
        symbol = {
            OperationStatus.SUCCESS: "✓",
            OperationStatus.SKIPPED: "→",
            OperationStatus.FAILED: "✗",
        }[result.status]

        typer.echo(
            f"{symbol} {result.repository}: {result.message}"
        )

    summary = summarize_results(results)

    typer.echo("")
    typer.echo("Summary")
    typer.echo("-------")
    typer.echo(f"Total:   {len(results)}")
    typer.echo(f"Success: {summary[OperationStatus.SUCCESS]}")
    typer.echo(f"Skipped: {summary[OperationStatus.SKIPPED]}")
    typer.echo(f"Failed:  {summary[OperationStatus.FAILED]}")

    if dry_run:
        typer.echo("")
        typer.echo("DRY RUN - No changes were made.")

    if summary[OperationStatus.FAILED] > 0:
        raise typer.Exit(code=1)


@app.command()
def delete(
    owner: str = typer.Option(
        ...,
        help="GitHub organization or user.",
    ),
    repos: str | None = typer.Option(
        None,
        help="Comma-separated repository names.",
    ),
    repos_file: str | None = typer.Option(
        None,
        "--repos-file",
        help="Path to a file containing repository names.",
    ),
    name: str = typer.Option(
        ...,
        help="Branch name to delete.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Show what would happen without making changes.",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        help="Skip confirmation.",
    ),
) -> None:
    """Delete a branch across multiple repositories."""

    if bool(repos) == bool(repos_file):
        raise typer.BadParameter(
            "Provide either --repos or --repos-file, but not both."
        )

    try:
        repositories = (
            parse_repositories(owner=owner, repos=repos)
            if repos is not None
            else parse_repositories_file(
                owner=owner,
                repos_file=repos_file,
            )
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    if not dry_run and not yes:
        confirmed = typer.confirm(
            f"Delete branch '{name}' from {len(repositories)} repositories?"
        )
        if not confirmed:
            typer.echo("Deletion cancelled.")
            raise typer.Exit()

    with GitHubApiClient() as client:
        operation = delete_branch_operation(
            client=client,
            branch=name,
            dry_run=dry_run,
        )
        results = execute_bulk(repositories, operation)

    for result in results:
        typer.echo(f"{result.repository}: {result.message}")

    summary = summarize_results(results)

    typer.echo("\nSummary")
    typer.echo(f"Total:   {len(results)}")
    typer.echo(f"Success: {summary[OperationStatus.SUCCESS]}")
    typer.echo(f"Skipped: {summary[OperationStatus.SKIPPED]}")
    typer.echo(f"Failed:  {summary[OperationStatus.FAILED]}")

    if dry_run:
        typer.echo("\nDRY RUN - No changes were made.")

    if summary[OperationStatus.FAILED]:
        raise typer.Exit(code=1)

@app.command()
def merge(
    owner: str = typer.Option(
        ...,
        help="GitHub organization or user.",
    ),
    repos: str | None = typer.Option(
        None,
        help="Comma-separated repository names.",
    ),
    repos_file: str | None = typer.Option(
        None,
        "--repos-file",
        help="Path to a file containing repository names.",
    ),
    source: str = typer.Option(
        ...,
        help="Source branch to merge.",
    ),
    target: str = typer.Option(
        ...,
        help="Target branch to merge into.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Show what would happen without making changes.",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        help="Skip confirmation.",
    ),
) -> None:
    """Merge a source branch into a target across repositories."""

    if bool(repos) == bool(repos_file):
        raise typer.BadParameter(
            "Provide either --repos or --repos-file, but not both."
        )

    try:
        repositories = (
            parse_repositories(owner=owner, repos=repos)
            if repos is not None
            else parse_repositories_file(
                owner=owner,
                repos_file=repos_file,
            )
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    if not dry_run and not yes:
        confirmed = typer.confirm(
            f"Merge branch '{source}' into '{target}' "
            f"in {len(repositories)} repositories?"
        )
        if not confirmed:
            typer.echo("Merge cancelled.")
            raise typer.Exit()

    with GitHubApiClient() as client:
        operation = merge_branch_operation(
            client=client,
            source=source,
            target=target,
            dry_run=dry_run,
        )
        results = execute_bulk(repositories, operation)

    typer.echo("\nGitPilot - Branch Merge")
    typer.echo("-----------------------")
    typer.echo(f"Owner:  {owner}")
    typer.echo(f"Source: {source}")
    typer.echo(f"Target: {target}")

    for result in results:
        typer.echo(f"{result.repository}: {result.message}")

    summary = summarize_results(results)

    typer.echo("\nSummary")
    typer.echo("-------")
    typer.echo(f"Total:   {len(results)}")
    typer.echo(f"Success: {summary[OperationStatus.SUCCESS]}")
    typer.echo(f"Skipped: {summary[OperationStatus.SKIPPED]}")
    typer.echo(f"Failed:  {summary[OperationStatus.FAILED]}")

    if dry_run:
        typer.echo("\nDRY RUN - No changes were made.")

    if summary[OperationStatus.FAILED]:
        raise typer.Exit(code=1)
