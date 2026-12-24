import typer

from devops_gitpilot.commands.branch import app as branch_app
from devops_gitpilot.commands.config import app as config_app
from devops_gitpilot.commands.environment import app as environment_app

app = typer.Typer(
    name="devops-gitpilot",
    help="CLI toolkit for automating GitHub organization management at scale.",
)

app.add_typer(branch_app, name="branch")
app.add_typer(config_app, name="config")
app.add_typer(environment_app, name="environment")


@app.command()
def version() -> None:
    """Show the devops-gitpilot version."""
    print("devops-gitpilot v0.1.0")


if __name__ == "__main__":
    app()
