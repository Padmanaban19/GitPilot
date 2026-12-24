from devops_gitpilot.core.configuration import EnvironmentTarget
from devops_gitpilot.core.repositories import RepositoryTarget
from devops_gitpilot.core.results import OperationStatus, RepositoryResult
from devops_gitpilot.github.client import GitHubClient


def create_environment_operation(
    client: GitHubClient,
    target: EnvironmentTarget,
    dry_run: bool = False,
):
    """Create an operation that creates a GitHub environment."""

    def operation(repository: RepositoryTarget) -> RepositoryResult:
        if dry_run:
            return RepositoryResult(
                owner=repository.owner,
                repository=repository.name,
                status=OperationStatus.SKIPPED,
                message=f"Would create environment '{target.name}'.",
            )

        client.create_environment(
            owner=repository.owner,
            repository=repository.name,
            environment=target.name,
        )

        return RepositoryResult(
            owner=repository.owner,
            repository=repository.name,
            status=OperationStatus.SUCCESS,
            message=f"Created environment '{target.name}'.",
        )

    return operation


def delete_environment_operation(
    client: GitHubClient,
    target: EnvironmentTarget,
    dry_run: bool = False,
):
    """Create an operation that deletes a GitHub environment."""

    def operation(repository: RepositoryTarget) -> RepositoryResult:
        if dry_run:
            return RepositoryResult(
                owner=repository.owner,
                repository=repository.name,
                status=OperationStatus.SKIPPED,
                message=f"Would delete environment '{target.name}'.",
            )

        client.delete_environment(
            owner=repository.owner,
            repository=repository.name,
            environment=target.name,
        )

        return RepositoryResult(
            owner=repository.owner,
            repository=repository.name,
            status=OperationStatus.SUCCESS,
            message=f"Deleted environment '{target.name}'.",
        )

    return operation