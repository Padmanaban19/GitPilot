import math
import time
from types import TracebackType
from typing import Self
from urllib.parse import quote

import httpx

from devops_gitpilot.github.auth import get_github_token
from devops_gitpilot.github.errors import GitHubApiError

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
MAX_RETRIES = 3
RETRY_DELAY = 1.0


class GitHubApiClient:
    """GitHub REST API client."""

    def __init__(
        self,
        token: str | None = None,
        retry_delay: float = RETRY_DELAY,
        timeout: float = 10.0,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        if token is None:
            token = get_github_token()

        if not token.strip():
            raise ValueError("GitHub token cannot be empty.")

        if max_retries < 0:
            raise ValueError("max_retries cannot be negative.")

        if retry_delay < 0:
            raise ValueError("retry_delay cannot be negative.")

        self._retry_delay = retry_delay
        self._max_retries = max_retries

        self._client = httpx.Client(
            base_url="https://api.github.com",
            timeout=timeout,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    def _get_retry_delay(
        self,
        response: httpx.Response,
        attempt: int,
    ) -> float:
        retry_after = response.headers.get("Retry-After")

        if retry_after is not None:
            try:
                delay = float(retry_after)
                if math.isfinite(delay) and delay >= 0:
                    return float(retry_after)
            except ValueError:
                pass

        return self._retry_delay * (2**attempt)

    def _request(
        self,
        method: str,
        url: str,
        **kwargs: object,
    ) -> httpx.Response:
        """Make an HTTP request with retries for transient failures."""

        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.request(method, url, **kwargs)
            except httpx.RequestError:
                if attempt == self._max_retries:
                    raise
                time.sleep(self._retry_delay * (2**attempt))
                continue

            if response.status_code not in RETRYABLE_STATUS_CODES:
                return response

            if attempt == self._max_retries:
                return response

            time.sleep(self._get_retry_delay(response, attempt))

        raise RuntimeError("Unexpected retry state.")

    def branch_exists(
        self,
        owner: str,
        repository: str,
        branch: str,
    ) -> bool:
        """Check whether a branch exists."""

        branch_path = quote(branch, safe="")

        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/git/ref/heads/{branch_path}",
        )

        if response.status_code == 404:
            return False

        self._raise_for_status(response)

        return True

    def create_branch(
        self,
        owner: str,
        repository: str,
        source: str,
        target: str,
    ) -> None:
        """Create a branch from an existing source branch."""

        if self.branch_exists(owner, repository, target):
            raise GitHubApiError(
                status_code=422,
                message=f"Branch '{target}' already exists.",
            )

        source_path = quote(source, safe="")

        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/git/ref/heads/{source_path}",
        )
        self._raise_for_status(response)

        source_sha = response.json()["object"]["sha"]

        response = self._request(
            "POST",
            f"/repos/{owner}/{repository}/git/refs",
            json={
                "ref": f"refs/heads/{target}",
                "sha": source_sha,
            },
        )
        self._raise_for_status(response)

    def delete_branch(
        self,
        owner: str,
        repository: str,
        branch: str,
    ) -> None:
        """Delete a branch from a repository."""
        branch_path = quote(branch, safe="")

        response = self._request(
            "DELETE",
            f"/repos/{owner}/{repository}/git/refs/heads/{branch_path}",
        )
        self._raise_for_status(response)

    def merge_branch(
        self,
        owner: str,
        repository: str,
        source: str,
        target: str,
    ) -> None:
        """Merge a source branch into a target branch."""

        response = self._request(
            "POST",
            f"/repos/{owner}/{repository}/merges",
            json={
                "base": target,
                "head": source,
            },
        )
        self._raise_for_status(response)

    def get_repository(
        self,
        owner: str,
        repository: str,
    ) -> dict:
        """Get repository information."""

        response = self._request("GET", f"/repos/{owner}/{repository}")
        self._raise_for_status(response)

        return response.json()

    def get_repository_variable(
        self,
        owner: str,
        repository: str,
        name: str,
    ) -> dict | None:
        """Get a repository variable by name."""
        variable_path = quote(name, safe="")

        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/actions/variables/{variable_path}",
        )

        if response.status_code == 404:
            return None

        self._raise_for_status(response)
        return response.json()

    def set_repository_variable(
        self,
        owner: str,
        repository: str,
        name: str,
        value: str,
    ) -> None:
        """Create or update a repository variable."""
        response = self._request(
            "POST",
            f"/repos/{owner}/{repository}/actions/variables",
            json={
                "name": name,
                "value": value,
            },
        )

        if response.status_code == 201:
            return

        if response.status_code in (409, 422):
            variable_path = quote(name, safe="")
            response = self._request(
                "PATCH",
                f"/repos/{owner}/{repository}/actions/variables/{variable_path}",
                json={
                    "name": name,
                    "value": value,
                },
            )

        self._raise_for_status(response)

    def delete_repository_variable(
        self,
        owner: str,
        repository: str,
        name: str,
    ) -> None:
        variable_path = quote(name, safe="")

        response = self._request(
            "DELETE",
            f"/repos/{owner}/{repository}/actions/variables/{variable_path}",
        )

        if response.status_code == 404:
            return

        self._raise_for_status(response)

    def delete_repository_secret(
        self,
        owner: str,
        repository: str,
        name: str,
    ) -> None:
        secret_path = quote(name, safe="")
        response = self._request(
            "DELETE",
            f"/repos/{owner}/{repository}/actions/secrets/{secret_path}",
        )
        if response.status_code == 404:
            return
        self._raise_for_status(response)

    def get_repository_secret_public_key(
        self,
        owner: str,
        repository: str,
    ) -> dict:
        """Get the public key used to encrypt repository secrets."""
        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/actions/secrets/public-key",
        )
        self._raise_for_status(response)
        return response.json()

    def get_repository_secret(
        self,
        owner: str,
        repository: str,
        name: str,
    ) -> dict | None:
        """Get a repository secret by name."""
        secret_path = quote(name, safe="")

        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/actions/secrets/{secret_path}",
        )
        if response.status_code == 404:
            return None
        self._raise_for_status(response)
        return response.json()

    def set_repository_secret(
        self,
        owner: str,
        repository: str,
        name: str,
        encrypted_value: str,
        key_id: str,
    ) -> None:
        """Create or update a repository secret."""
        secret_path = quote(name, safe="")

        response = self._request(
            "PUT",
            f"/repos/{owner}/{repository}/actions/secrets/{secret_path}",
            json={
                "encrypted_value": encrypted_value,
                "key_id": key_id,
            },
        )

        if response.status_code not in {201, 204}:
            self._raise_for_status(response)

    def get_environment(
        self,
        owner: str,
        repository: str,
        environment: str,
    ) -> dict | None:
        environment_path = quote(environment, safe="")

        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/environments/{environment_path}",
        )

        if response.status_code == 404:
            return None

        self._raise_for_status(response)
        return response.json()


    def create_environment(
        self,
        owner: str,
        repository: str,
        environment: str,
    ) -> None:
        environment_path = quote(environment, safe="")

        response = self._request(
            "PUT",
            f"/repos/{owner}/{repository}/environments/{environment_path}",
        )

        self._raise_for_status(response)


    def delete_environment(
        self,
        owner: str,
        repository: str,
        environment: str,
    ) -> None:
        environment_path = quote(environment, safe="")
        
        response = self._request(
            "DELETE",
            f"/repos/{owner}/{repository}/environments/{environment_path}",
        )

        if response.status_code == 404:
            return

        self._raise_for_status(response)

    def get_environment_variable(
        self,
        owner: str,
        repository: str,
        environment: str,
        name: str,
    ) -> dict | None:
        variable_path = quote(name, safe="")
        environment_path = quote(environment, safe="")

        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/environments/"
            f"{environment_path}/variables/{variable_path}",
        )

        if response.status_code == 404:
            return None

        self._raise_for_status(response)
        return response.json()


    def set_environment_variable(
        self,
        owner: str,
        repository: str,
        environment: str,
        name: str,
        value: str,
    ) -> None:
        environment_path = quote(environment, safe="")
        variable_path = quote(name, safe="")

        response = self._request(
            "POST",
            f"/repos/{owner}/{repository}/environments/"
            f"{environment_path}/variables",
            json={
                "name": name,
                "value": value,
            },
        )

        if response.status_code == 201:
            return

        if response.status_code in (409, 422):
            response = self._request(
                "PATCH",
                f"/repos/{owner}/{repository}/environments/"
                f"{environment_path}/variables/{variable_path}",
                json={
                    "name": name,
                    "value": value,
                },
            )

        self._raise_for_status(response)

    def get_environment_secret_public_key(
        self,
        owner: str,
        repository: str,
        environment: str,
    ) -> dict:
        environment_path = quote(environment, safe="")

        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/environments/"
            f"{environment_path}/secrets/public-key",
        )

        self._raise_for_status(response)
        return response.json()

    def get_environment_secret(
        self,
        owner: str,
        repository: str,
        environment: str,
        name: str,
    ) -> dict | None:
        environment_path = quote(environment, safe="")
        secret_path = quote(name, safe="")

        response = self._request(
            "GET",
            f"/repos/{owner}/{repository}/environments/"
            f"{environment_path}/secrets/{secret_path}",
        )

        if response.status_code == 404:
            return None

        self._raise_for_status(response)
        return response.json()

    def set_environment_secret(
        self,
        owner: str,
        repository: str,
        environment: str,
        name: str,
        encrypted_value: str,
        key_id: str,
    ) -> None:
        environment_path = quote(environment, safe="")
        secret_path = quote(name, safe="")

        response = self._request(
            "PUT",
            f"/repos/{owner}/{repository}/environments/"
            f"{environment_path}/secrets/{secret_path}",
            json={
                "encrypted_value": encrypted_value,
                "key_id": key_id,
            },
        )

        if response.status_code not in {201, 204}:
            self._raise_for_status(response)

    def delete_environment_variable(
        self,
        owner: str,
        repository: str,
        environment: str,
        name: str,
    ) -> None:
        environment_path = quote(environment, safe="")
        variable_path = quote(name, safe="")

        response = self._request(
            "DELETE",
            f"/repos/{owner}/{repository}/environments/"
            f"{environment_path}/variables/{variable_path}",
        )

        if response.status_code == 404:
            return

        self._raise_for_status(response)


    def delete_environment_secret(
        self,
        owner: str,
        repository: str,
        environment: str,
        name: str,
    ) -> None:
        environment_path = quote(environment, safe="")
        secret_path = quote(name, safe="")

        response = self._request(
            "DELETE",
            f"/repos/{owner}/{repository}/environments/"
            f"{environment_path}/secrets/{secret_path}",
        )

        if response.status_code == 404:
            return

        self._raise_for_status(response)

    def _raise_for_status(
        self,
        response: httpx.Response,
    ) -> None:
        """Raise a GitHub-specific error for unsuccessful responses."""

        if response.is_success:
            return

        try:
            data = response.json()
            message = data.get("message", response.text)
        except ValueError:
            message = response.text

        raise GitHubApiError(
            status_code=response.status_code,
            message=message,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()
