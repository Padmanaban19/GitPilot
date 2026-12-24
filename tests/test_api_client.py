import json
from unittest.mock import Mock

import httpx
import pytest

from devops_gitpilot.github.api_client import GitHubApiClient
from devops_gitpilot.github.errors import GitHubApiError


def test_get_repository_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/repos/company/repoA"
        assert request.headers["Authorization"] == "Bearer test-token"

        return httpx.Response(
            200,
            json={
                "name": "repoA",
                "private": False,
            },
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer test-token",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )

    repository = client.get_repository(
        "company",
        "repoA",
    )

    assert repository["name"] == "repoA"
    assert repository["private"] is False

    client.close()


def test_get_repository_raises_api_error():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={"message": "Not Found"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    with pytest.raises(
        GitHubApiError,
        match="GitHub API error \\(404\\): Not Found",
    ):
        client.get_repository(
            "company",
            "does-not-exist",
        )

    client.close()


def test_branch_exists_returns_true():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/repos/company/repoA/git/ref/heads/main"

        return httpx.Response(
            200,
            json={
                "ref": "refs/heads/main",
            },
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    assert client.branch_exists(
        "company",
        "repoA",
        "main",
    ) is True

    client.close()


def test_branch_exists_returns_false_for_missing_branch():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={"message": "Not Found"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    assert client.branch_exists(
        "company",
        "repoA",
        "does-not-exist",
    ) is False

    client.close()

def test_create_branch_success():
    client = GitHubApiClient(token="test-token")

    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        if request.method == "GET":
            if request.url.path.endswith("/git/ref/heads/dev/test"):
                return httpx.Response(
                    404,
                    json={"message": "Not Found"},
                )

            if request.url.path.endswith("/git/ref/heads/main"):
                return httpx.Response(
                    200,
                    json={
                        "object": {
                            "sha": "abc123",
                        },
                    },
                )

            raise AssertionError(
                f"Unexpected GET path: {request.url.path}"
            )

        if request.method == "POST":
            assert request.url.path == "/repos/company/repoA/git/refs"

            assert json.loads(request.content) == {
                "ref": "refs/heads/dev/test",
                "sha": "abc123",
            }

            return httpx.Response(
                201,
                json={
                    "ref": "refs/heads/dev/test",
                },
            )

        raise AssertionError(f"Unexpected request: {request.method}")

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )
        
    client.create_branch(
        owner="company",
        repository="repoA",
        source="main",
        target="dev/test",
    )

    assert len(requests) == 3
    assert requests[0].method == "GET"
    assert requests[1].method == "GET"
    assert requests[2].method == "POST"
    client.close()


def test_client_uses_ten_second_timeout() -> None:
    client = GitHubApiClient(token="test-token")

    assert client._client.timeout.connect == 10.0
    assert client._client.timeout.read == 10.0
    assert client._client.timeout.write == 10.0
    assert client._client.timeout.pool == 10.0

    client.close()


def test_client_accepts_custom_timeout() -> None:
    client = GitHubApiClient(
        token="test-token",
        timeout=30.0,
    )

    assert client._client.timeout.read == 30.0

    client.close()


def test_client_accepts_custom_max_retries() -> None:
    client = GitHubApiClient(
        token="test-token",
        max_retries=5,
    )

    assert client._max_retries == 5

    client.close()
        

@pytest.mark.parametrize(
    ("status_code", "message"),
    [
        (401, "Bad credentials"),
        (403, "Resource access denied"),
    ],
)
def test_raise_for_status_uses_github_error_message(
    status_code: int,
    message: str,
) -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(
        status_code,
        json={"message": message},
    )

    with pytest.raises(GitHubApiError) as exc_info:
        client._raise_for_status(response)

    assert exc_info.value.status_code == status_code
    assert exc_info.value.message == message

    client.close()


def test_client_context_manager_closes_client() -> None:
    with GitHubApiClient(token="test-token") as client:
        assert not client._client.is_closed

    assert client._client.is_closed


def test_request_retries_transient_failures() -> None:
    client = GitHubApiClient(token="test-token", retry_delay=0)

    responses = [
        httpx.Response(503),
        httpx.Response(503),
        httpx.Response(200),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    client._client = httpx.Client(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )

    response = client._request("GET", "/test")

    assert response.status_code == 200
    assert len(responses) == 0

    client.close()


def test_request_stops_after_max_retries() -> None:
    client = GitHubApiClient(token="test-token", retry_delay=0)

    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    client._client = httpx.Client(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )


    response = client._request("GET", "/test")

    assert response.status_code == 503
    assert attempts == 4

    client.close()


def test_request_retries_network_errors() -> None:
    client = GitHubApiClient(token="test-token", retry_delay=0)

    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1

        if attempts < 3:
            raise httpx.ConnectError(
                "Connection failed",
                request=request,
            )

        return httpx.Response(200)

    client._client = httpx.Client(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )

    response = client._request("GET", "/test")

    assert response.status_code == 200
    assert attempts == 3

    client.close()


def test_request_uses_exponential_backoff(monkeypatch) -> None:
    client = GitHubApiClient(token="test-token", retry_delay=1)

    responses = [
        httpx.Response(503),
        httpx.Response(503),
        httpx.Response(200),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    client._client = httpx.Client(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )

    delays: list[float] = []

    monkeypatch.setattr(
        "devops_gitpilot.github.api_client.time.sleep",
        delays.append,
    )

    response = client._request("GET", "/test")

    assert response.status_code == 200
    assert delays == [1, 2]

    client.close()


def test_request_respects_retry_after_header(monkeypatch) -> None:
    client = GitHubApiClient(token="test-token", retry_delay=1)

    responses = [
        httpx.Response(429, headers={"Retry-After": "5"}),
        httpx.Response(200),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    client._client = httpx.Client(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )

    delays: list[float] = []

    monkeypatch.setattr(
        "devops_gitpilot.github.api_client.time.sleep",
        delays.append,
    )

    response = client._request("GET", "/test")

    assert response.status_code == 200
    assert delays == [5]

    client.close()


def test_get_repository_variable_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert (
            request.url.path
            == "/repos/company/repoA/actions/variables/APP_ENV"
        )

        return httpx.Response(
            200,
            json={
                "name": "APP_ENV",
                "value": "production",
            },
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    variable = client.get_repository_variable(
        owner="company",
        repository="repoA",
        name="APP_ENV",
    )

    assert variable == {
        "name": "APP_ENV",
        "value": "production",
    }

    client.close()

def test_get_repository_variable_returns_none_for_missing_variable():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert (
            request.url.path
            == "/repos/company/repoA/actions/variables/DOES_NOT_EXIST"
        )

        return httpx.Response(
            404,
            json={"message": "Not Found"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    variable = client.get_repository_variable(
        owner="company",
        repository="repoA",
        name="DOES_NOT_EXIST",
    )

    assert variable is None

    client.close()

def test_set_repository_variable_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert (
            request.url.path
            == "/repos/company/repoA/actions/variables"
        )
        assert json.loads(request.content) == {
            "name": "APP_ENV",
            "value": "production",
        }

        return httpx.Response(
            201,
            json={
                "name": "APP_ENV",
                "value": "production",
            },
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.set_repository_variable(
        owner="company",
        repository="repoA",
        name="APP_ENV",
        value="production",
    )

    client.close()

def test_set_repository_variable_updates_existing_variable():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert (
                request.url.path
                == "/repos/company/repoA/actions/variables"
            )
            assert json.loads(request.content) == {
                "name": "APP_ENV",
                "value": "production",
            }

            return httpx.Response(
                422,
                json={"message": "Validation Failed"},
            )

        if request.method == "PATCH":
            assert (
                request.url.path
                == "/repos/company/repoA/actions/variables/APP_ENV"
            )
            assert json.loads(request.content) == {
                "name": "APP_ENV",
                "value": "production",
            }

            return httpx.Response(204)

        raise AssertionError(f"Unexpected request: {request.method}")


    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.set_repository_variable(
        owner="company",
        repository="repoA",
        name="APP_ENV",
        value="production",
    )

    client.close()


def test_get_repository_secret_public_key_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert (
            request.url.path
            == "/repos/company/repoA/actions/secrets/public-key"
        )

        return httpx.Response(
            200,
            json={
                "key_id": "123456",
                "key": "public-key-value",
            },
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    public_key = client.get_repository_secret_public_key(
        owner="company",
        repository="repoA",
    )

    assert public_key == {
        "key_id": "123456",
        "key": "public-key-value",
    }

    client.close()

def test_get_repository_secret_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert (
            request.url.path
            == "/repos/company/repoA/actions/secrets/MY_SECRET"
        )

        return httpx.Response(
            200,
            json={
                "name": "MY_SECRET",
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-02T00:00:00Z",
            },
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    secret = client.get_repository_secret(
        owner="company",
        repository="repoA",
        name="MY_SECRET",
    )

    assert secret == {
        "name": "MY_SECRET",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
    }

    client.close()

def test_get_repository_secret_missing():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    secret = client.get_repository_secret(
        owner="company",
        repository="repoA",
        name="MISSING_SECRET",
    )

    assert secret is None

    client.close()

def test_set_repository_secret_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "PUT"
        assert (
            request.url.path
            == "/repos/company/repoA/actions/secrets/MY_SECRET"
        )
        assert request.read().decode() == (
            '{"encrypted_value":"encrypted-value","key_id":"123456"}'
        )

        return httpx.Response(201)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.set_repository_secret(
        owner="company",
        repository="repoA",
        name="MY_SECRET",
        encrypted_value="encrypted-value",
        key_id="123456",
    )

    client.close()

def test_set_repository_secret_update_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "PUT"
        assert (
            request.url.path
            == "/repos/company/repoA/actions/secrets/MY_SECRET"
        )

        return httpx.Response(204)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.set_repository_secret(
        owner="company",
        repository="repoA",
        name="MY_SECRET",
        encrypted_value="encrypted-value",
        key_id="123456",
    )

    client.close()

def test_get_environment_returns_environment() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(
        200,
        json={"name": "production"},
    )

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment(
        owner="acme",
        repository="app",
        environment="production",
    )

    assert result == {"name": "production"}


def test_get_environment_returns_none_when_missing() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(404)

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment(
        owner="acme",
        repository="app",
        environment="production",
    )

    assert result is None


def test_create_environment() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(200)

    client._client = Mock()
    client._client.request.return_value = response

    client.create_environment(
        owner="acme",
        repository="app",
        environment="production",
    )

    request = client._client.request.call_args
    assert request.args == (
        "PUT",
        "/repos/acme/app/environments/production",
    )


def test_delete_environment() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(204)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_environment(
        owner="acme",
        repository="app",
        environment="production",
    )

    request = client._client.request.call_args
    assert request.args == (
        "DELETE",
        "/repos/acme/app/environments/production",
    )

def test_environment_name_is_url_encoded() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(
        200,
        json={"name": "production/release"},
    )

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment(
        owner="acme",
        repository="app",
        environment="production/release",
    )

    assert result == {"name": "production/release"}

    request = client._client.request.call_args
    assert request.args == (
        "GET",
        "/repos/acme/app/environments/production%2Frelease",
    )

def test_get_environment_variable_returns_variable() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(
        200,
        json={
            "name": "API_URL",
            "value": "https://api.example.com",
        },
    )

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment_variable(
        owner="acme",
        repository="app",
        environment="production",
        name="API_URL",
    )

    assert result == {
        "name": "API_URL",
        "value": "https://api.example.com",
    }


def test_get_environment_variable_returns_none_when_missing() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(404)

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment_variable(
        owner="acme",
        repository="app",
        environment="production",
        name="API_URL",
    )

    assert result is None


def test_set_environment_variable_creates_variable() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(201)

    client._client = Mock()
    client._client.request.return_value = response

    client.set_environment_variable(
        owner="acme",
        repository="app",
        environment="production",
        name="API_URL",
        value="https://api.example.com",
    )

    request = client._client.request.call_args

    assert request.args == (
        "POST",
        "/repos/acme/app/environments/production/variables",
    )
    assert request.kwargs["json"] == {
        "name": "API_URL",
        "value": "https://api.example.com",
    }


def test_set_environment_variable_updates_existing_variable() -> None:
    client = GitHubApiClient(token="test-token")

    create_response = httpx.Response(422)
    update_response = httpx.Response(204)

    client._client = Mock()
    client._client.request.side_effect = [
        create_response,
        update_response,
    ]

    client.set_environment_variable(
        owner="acme",
        repository="app",
        environment="production",
        name="API_URL",
        value="https://new.example.com",
    )

    assert client._client.request.call_count == 2

    first_request = client._client.request.call_args_list[0]
    second_request = client._client.request.call_args_list[1]

    assert first_request.args == (
        "POST",
        "/repos/acme/app/environments/production/variables",
    )

    assert second_request.args == (
        "PATCH",
        "/repos/acme/app/environments/production/variables/API_URL",
    )

    assert second_request.kwargs["json"] == {
        "name": "API_URL",
        "value": "https://new.example.com",
    }

def test_environment_variable_path_url_encodes_environment_name() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(
        200,
        json={"name": "API_URL", "value": "test"},
    )

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment_variable(
        owner="acme",
        repository="app",
        environment="production/release",
        name="API_URL",
    )

    assert result == {
        "name": "API_URL",
        "value": "test",
    }

    request = client._client.request.call_args

    assert request.args == (
        "GET",
        "/repos/acme/app/environments/production%2Frelease/variables/API_URL",
    )

def test_get_environment_secret_public_key() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(
        200,
        json={
            "key_id": "environment-key-id",
            "key": "environment-public-key",
        },
    )

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment_secret_public_key(
        owner="acme",
        repository="app",
        environment="production",
    )

    assert result == {
        "key_id": "environment-key-id",
        "key": "environment-public-key",
    }

    request = client._client.request.call_args

    assert request.args == (
        "GET",
        "/repos/acme/app/environments/production/secrets/public-key",
    )

def test_get_environment_secret_returns_secret() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(
        200,
        json={
            "name": "API_KEY",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        },
    )

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment_secret(
        owner="acme",
        repository="app",
        environment="production",
        name="API_KEY",
    )

    assert result == {
        "name": "API_KEY",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
    }


def test_get_environment_secret_returns_none_when_missing() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(404)

    client._client = Mock()
    client._client.request.return_value = response

    result = client.get_environment_secret(
        owner="acme",
        repository="app",
        environment="production",
        name="API_KEY",
    )

    assert result is None

def test_set_environment_secret_creates_secret() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(201)

    client._client = Mock()
    client._client.request.return_value = response

    client.set_environment_secret(
        owner="acme",
        repository="app",
        environment="production",
        name="API_KEY",
        encrypted_value="encrypted-value",
        key_id="environment-key-id",
    )

    request = client._client.request.call_args

    assert request.args == (
        "PUT",
        "/repos/acme/app/environments/production/secrets/API_KEY",
    )
    assert request.kwargs["json"] == {
        "encrypted_value": "encrypted-value",
        "key_id": "environment-key-id",
    }


def test_set_environment_secret_accepts_update_and_encodes_environment() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(204)

    client._client = Mock()
    client._client.request.return_value = response

    client.set_environment_secret(
        owner="acme",
        repository="app",
        environment="production/release",
        name="API_KEY",
        encrypted_value="encrypted-value",
        key_id="environment-key-id",
    )

    request = client._client.request.call_args

    assert request.args == (
        "PUT",
        "/repos/acme/app/environments/production%2Frelease/secrets/API_KEY",
    )
    assert request.kwargs["json"] == {
        "encrypted_value": "encrypted-value",
        "key_id": "environment-key-id",
    }

def test_delete_environment_variable() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(204)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_environment_variable(
        owner="acme",
        repository="app",
        environment="production",
        name="API_URL",
    )

    request = client._client.request.call_args

    assert request.args == (
        "DELETE",
        "/repos/acme/app/environments/production/variables/API_URL",
    )


def test_delete_environment_variable_returns_safely_when_missing() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(404)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_environment_variable(
        owner="acme",
        repository="app",
        environment="production",
        name="API_URL",
    )


def test_delete_environment_secret() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(204)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_environment_secret(
        owner="acme",
        repository="app",
        environment="production",
        name="API_KEY",
    )

    request = client._client.request.call_args

    assert request.args == (
        "DELETE",
        "/repos/acme/app/environments/production/secrets/API_KEY",
    )


def test_delete_environment_secret_encodes_environment_name() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(204)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_environment_secret(
        owner="acme",
        repository="app",
        environment="production/release",
        name="API_KEY",
    )

    request = client._client.request.call_args

    assert request.args == (
        "DELETE",
        "/repos/acme/app/environments/production%2Frelease/secrets/API_KEY",
    )

def test_delete_repository_variable() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(204)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_repository_variable(
        owner="acme",
        repository="app",
        name="APP_ENV",
    )

    request = client._client.request.call_args

    assert request.args == (
        "DELETE",
        "/repos/acme/app/actions/variables/APP_ENV",
    )


def test_delete_repository_variable_returns_safely_when_missing() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(404)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_repository_variable(
        owner="acme",
        repository="app",
        name="APP_ENV",
    )


def test_raise_for_status_falls_back_to_response_text() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(
        500,
        content=b"Internal server failure",
    )

    with pytest.raises(GitHubApiError) as exc_info:
        client._raise_for_status(response)

    assert exc_info.value.status_code == 500
    assert exc_info.value.message == "Internal server failure"

    client.close()

def test_delete_repository_secret() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(204)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_repository_secret(
        owner="acme",
        repository="app",
        name="APP_SECRET",
    )

    request = client._client.request.call_args

    assert request.args == (
        "DELETE",
        "/repos/acme/app/actions/secrets/APP_SECRET",
    )


def test_delete_repository_secret_returns_safely_when_missing() -> None:
    client = GitHubApiClient(token="test-token")

    response = httpx.Response(404)

    client._client = Mock()
    client._client.request.return_value = response

    client.delete_repository_secret(
        owner="acme",
        repository="app",
        name="APP_SECRET",
    )


def test_delete_branch_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.raw_path == (b"/repos/company/repoA/git/refs/heads/dev%2Ftest")
        return httpx.Response(204)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.delete_branch(
        owner="company",
        repository="repoA",
        branch="dev/test",
    )

    client.close()


def test_delete_branch_raises_api_error():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        return httpx.Response(
            422,
            json={"message": "Cannot delete protected branch"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    with pytest.raises(
        GitHubApiError,
        match="GitHub API error \\(422\\): Cannot delete protected branch",
    ):
        client.delete_branch(
            owner="company",
            repository="repoA",
            branch="dev/test",
        )

    client.close()


def test_delete_branch_missing_branch_raises_api_error():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={"message": "Not Found"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    with pytest.raises(
        GitHubApiError,
        match="GitHub API error \\(404\\): Not Found",
    ):
        client.delete_branch(
            owner="company",
            repository="repoA",
            branch="missing-branch",
        )

    client.close()


def test_merge_branch_success():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/repos/company/repoA/merges"
        assert json.loads(request.content) == {
            "base": "main",
            "head": "feature/login",
        }
        return httpx.Response(
            201,
            json={"sha": "abc123"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.merge_branch(
        owner="company",
        repository="repoA",
        source="feature/login",
        target="main",
    )

    client.close()


def test_merge_branch_conflict_raises_api_error():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        return httpx.Response(
            409,
            json={"message": "Merge conflict"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    with pytest.raises(
        GitHubApiError,
        match="GitHub API error \\(409\\): Merge conflict",
    ):
        client.merge_branch(
            owner="company",
            repository="repoA",
            source="feature/login",
            target="main",
        )

    client.close()


def test_merge_branch_missing_head_raises_api_error():
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={"message": "Not Found"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    with pytest.raises(
        GitHubApiError,
        match="GitHub API error \\(404\\): Not Found",
    ):
        client.merge_branch(
            owner="company",
            repository="repoA",
            source="missing-branch",
            target="main",
        )

    client.close()


def test_request_respects_custom_max_retries() -> None:
    client = GitHubApiClient(
        token="test-token",
        retry_delay=0,
        max_retries=5,
    )

    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    client._client = httpx.Client(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )

    response = client._request("GET", "/test")

    assert response.status_code == 503
    assert attempts == 6

    client.close()


def test_branch_exists_encodes_branch_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.raw_path == (
            b"/repos/company/repoA/git/ref/heads/release%2F1.0"
        )
        return httpx.Response(
            200,
            json={"ref": "refs/heads/release/1.0"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    assert client.branch_exists(
        "company",
        "repoA",
        "release/1.0",
    ) is True

    client.close()


def test_create_branch_encodes_source_branch_name() -> None:
    client = GitHubApiClient(token="test-token")

    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        if request.method == "GET":
            if request.url.raw_path == (
                b"/repos/company/repoA/git/ref/heads/release%2F1.0"
            ):
                return httpx.Response(
                    200,
                    json={"object": {"sha": "test-sha"}},
                )

            return httpx.Response(404)

        return httpx.Response(201, json={"ref": "refs/heads/new-branch"})

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.create_branch(
        "company",
        "repoA",
        "release/1.0",
        "new-branch",
    )

    assert requests[0].url.raw_path == (
        b"/repos/company/repoA/git/ref/heads/new-branch"
    )
    assert requests[1].url.raw_path == (
        b"/repos/company/repoA/git/ref/heads/release%2F1.0"
    )

    client.close()


def test_get_repository_variable_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.raw_path == (
            b"/repos/company/repoA/actions/variables/APP%2FENV"
        )
        return httpx.Response(
            200,
            json={"name": "APP/ENV", "value": "production"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    variable = client.get_repository_variable(
        owner="company",
        repository="repoA",
        name="APP/ENV",
    )

    assert variable == {"name": "APP/ENV", "value": "production"}

    client.close()


def test_delete_repository_variable_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.raw_path == (
            b"/repos/company/repoA/actions/variables/APP%2FENV"
        )
        return httpx.Response(204)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.delete_repository_variable(
        owner="company",
        repository="repoA",
        name="APP/ENV",
    )

    client.close()


def test_get_repository_secret_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.raw_path == (
            b"/repos/company/repoA/actions/secrets/APP%2FENV"
        )
        return httpx.Response(
            200,
            json={"name": "APP/ENV"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    secret = client.get_repository_secret(
        owner="company",
        repository="repoA",
        name="APP/ENV",
    )

    assert secret == {"name": "APP/ENV"}

    client.close()


def test_set_repository_secret_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "PUT"
        assert request.url.raw_path == (
            b"/repos/company/repoA/actions/secrets/APP%2FENV"
        )
        assert request.read() == (
            b'{"encrypted_value":"encrypted-data","key_id":"key-123"}'
        )
        return httpx.Response(201)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.set_repository_secret(
        owner="company",
        repository="repoA",
        name="APP/ENV",
        encrypted_value="encrypted-data",
        key_id="key-123",
    )

    client.close()


def test_delete_repository_secret_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.raw_path == (
            b"/repos/company/repoA/actions/secrets/APP%2FENV"
        )
        return httpx.Response(204)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.delete_repository_secret(
        owner="company",
        repository="repoA",
        name="APP/ENV",
    )

    client.close()


def test_get_environment_variable_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.raw_path == (
            b"/repos/company/repoA/environments/"
            b"Production%2FBlue/variables/APP%2FENV"
        )
        return httpx.Response(
            200,
            json={"name": "APP/ENV", "value": "production"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    variable = client.get_environment_variable(
        owner="company",
        repository="repoA",
        environment="Production/Blue",
        name="APP/ENV",
    )

    assert variable == {"name": "APP/ENV", "value": "production"}

    client.close()


def test_set_environment_variable_encodes_name_on_update() -> None:
    client = GitHubApiClient(token="test-token")
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1

        if calls == 1:
            assert request.method == "POST"
            assert request.url.raw_path == (
                b"/repos/company/repoA/environments/"
                b"Production%2FBlue/variables"
            )
            return httpx.Response(409)

        assert request.method == "PATCH"
        assert request.url.raw_path == (
            b"/repos/company/repoA/environments/"
            b"Production%2FBlue/variables/APP%2FENV"
        )
        return httpx.Response(204)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.set_environment_variable(
        owner="company",
        repository="repoA",
        environment="Production/Blue",
        name="APP/ENV",
        value="production",
    )

    assert calls == 2
    client.close()


def test_get_environment_secret_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.raw_path == (
            b"/repos/company/repoA/environments/"
            b"Production%2FBlue/secrets/APP%2FENV"
        )
        return httpx.Response(
            200,
            json={"name": "APP/ENV"},
        )

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    secret = client.get_environment_secret(
        owner="company",
        repository="repoA",
        environment="Production/Blue",
        name="APP/ENV",
    )

    assert secret == {"name": "APP/ENV"}
    client.close()


def test_set_environment_secret_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "PUT"
        assert request.url.raw_path == (
            b"/repos/company/repoA/environments/"
            b"Production%2FBlue/secrets/APP%2FENV"
        )
        assert request.read() == (
            b'{"encrypted_value":"encrypted-data","key_id":"key-123"}'
        )
        return httpx.Response(201)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.set_environment_secret(
        owner="company",
        repository="repoA",
        environment="Production/Blue",
        name="APP/ENV",
        encrypted_value="encrypted-data",
        key_id="key-123",
    )

    client.close()


def test_delete_environment_variable_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.raw_path == (
            b"/repos/company/repoA/environments/"
            b"Production%2FBlue/variables/APP%2FENV"
        )
        return httpx.Response(204)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.delete_environment_variable(
        owner="company",
        repository="repoA",
        environment="Production/Blue",
        name="APP/ENV",
    )

    client.close()


def test_delete_environment_secret_encodes_name() -> None:
    client = GitHubApiClient(token="test-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.raw_path == (
            b"/repos/company/repoA/environments/"
            b"Production%2FBlue/secrets/APP%2FENV"
        )
        return httpx.Response(204)

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    )

    client.delete_environment_secret(
        owner="company",
        repository="repoA",
        environment="Production/Blue",
        name="APP/ENV",
    )

    client.close()


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"max_retries": -1}, "max_retries"),
        ({"retry_delay": -1}, "retry_delay"),
    ],
)
def test_client_rejects_negative_retry_configuration(
    kwargs: dict,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        GitHubApiClient(token="test-token", **kwargs)


@pytest.mark.parametrize(
    "retry_after",
    ["-5", "nan", "inf", "-inf", "invalid"],
)
def test_request_ignores_invalid_retry_after(
    monkeypatch,
    retry_after: str,
) -> None:
    client = GitHubApiClient(token="test-token", retry_delay=2)

    responses = [
        httpx.Response(429, headers={"Retry-After": retry_after}),
        httpx.Response(200),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    client._client = httpx.Client(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )

    delays: list[float] = []
    monkeypatch.setattr(
        "devops_gitpilot.github.api_client.time.sleep",
        delays.append,
    )

    response = client._request("GET", "/test")

    assert response.status_code == 200
    assert delays == [2]

    client.close()