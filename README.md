# devops-gitpilot

**Automate GitHub organization management at scale.**

devops-gitpilot is an open-source Python CLI toolkit for DevSecOps, Platform Engineering, and Release Engineering teams. It helps automate repetitive GitHub administration tasks across multiple repositories through a consistent command-line interface.

Instead of manually performing the same operation across dozens or hundreds of repositories, devops-gitpilot provides bulk operations with dry-run support and execution summaries.

## Features

### Branch management
- Create branches across multiple repositories.
- Delete branches across multiple repositories.
- Merge source branches into target branches.
- Dry-run support.
- Confirmation before destructive operations.

### Repository and environment configuration
- Create and manage repository variables.
- Create and manage repository secrets.
- Create and manage environment variables.
- Create and manage environment secrets.
- Retrieve configuration information.
- Delete configuration values.

### GitHub environments
- Create environments across multiple repositories.
- Delete environments across multiple repositories.
- Dry-run support and confirmation for deletion.

### Bulk operations
- Accept comma-separated repository names.
- Read repository names from a text file.
- Execute operations across multiple repositories.
- Display per-repository results and execution summaries.

## Requirements

- Python 3.11+
- GitHub CLI (`gh`) for the authentication fallback.
- A GitHub token with the permissions required for the requested operations.

## Installation

### From source

Clone the repository:

```powershell
git clone https://github.com/Padmanaban19/devops-gitpilot.git
cd devops-gitpilot
```

Install dependencies and the project using `uv`:

```powershell
uv sync
```

Run devops-gitpilot:

```powershell
uv run devops-gitpilot --help
```

## Authentication

devops-gitpilot supports two authentication methods.

**Option 1: Environment variable**

PowerShell:

```powershell
$env:GITHUB_TOKEN = "your-github-token"
```

**Option 2: GitHub CLI**

```powershell
gh auth login
```

devops-gitpilot checks `GITHUB_TOKEN` first and falls back to `gh auth token` when the environment variable is not set.

Use a token with the minimum permissions necessary for your intended operations. Avoid committing tokens or secret values to source control.

## Usage

### Version

Display the installed devops-gitpilot version:

```powershell
devops-gitpilot version
```

### Repository selection

devops-gitpilot supports two ways to specify repositories.

**Comma-separated repository names:**

```powershell
devops-gitpilot branch create `
    --owner your-org `
    --repos repo-one,repo-two `
    --source main `
    --target release/1.0
```

**Repository file:**

Create a `repos.txt` file:

```text
repo-one
repo-two
repo-three
```

Then use:

```powershell
devops-gitpilot branch create `
    --owner your-org `
    --repos-file repos.txt `
    --source main `
    --target release/1.0
```

### Branch management

**Create branches:**

```powershell
devops-gitpilot branch create `
    --owner your-org `
    --repos-file repos.txt `
    --source main `
    --target release/1.0
```

**Preview branch creation:**

```powershell
devops-gitpilot branch create `
    --owner your-org `
    --repos-file repos.txt `
    --source main `
    --target release/1.0 `
    --dry-run
```

**Delete a branch:**

```powershell
devops-gitpilot branch delete `
    --owner your-org `
    --repos-file repos.txt `
    --name release/1.0
```

**Merge branches:**

```powershell
devops-gitpilot branch merge `
    --owner your-org `
    --repos-file repos.txt `
    --source feature/update `
    --target main
```

Preview a merge by adding `--dry-run`.

Destructive operations support confirmation prompts. Use `--yes` to skip confirmation when appropriate.

### Repository variables

**Set a repository variable:**

```powershell
devops-gitpilot config set `
    --owner your-org `
    --repos-file repos.txt `
    --name APP_ENV `
    --value production
```

**Get a repository variable:**

```powershell
devops-gitpilot config get `
    --owner your-org `
    --repos-file repos.txt `
    --name APP_ENV
```

**Delete a repository variable:**

```powershell
devops-gitpilot config delete `
    --owner your-org `
    --repos-file repos.txt `
    --name APP_ENV
```

### Repository secrets

devops-gitpilot uses interactive hidden input when setting secrets without providing a value argument.

**Set a repository secret:**

```powershell
devops-gitpilot config set `
    --owner your-org `
    --repos-file repos.txt `
    --name API_KEY `
    --secret
```

devops-gitpilot prompts for the secret value without displaying the input.

**Delete a repository secret:**

```powershell
devops-gitpilot config delete `
    --owner your-org `
    --repos-file repos.txt `
    --name API_KEY `
    --secret
```

GitHub does not expose the plaintext value of an existing Actions secret through its API. Do not expect secret retrieval to return the original secret value.

### Environment variables and secrets

Use `--environment` to target a GitHub environment instead of repository-level configuration.

**Set an environment variable:**

```powershell
devops-gitpilot config set `
    --owner your-org `
    --repos-file repos.txt `
    --environment production `
    --name APP_ENV `
    --value production
```

**Set an environment secret:**

```powershell
devops-gitpilot config set `
    --owner your-org `
    --repos-file repos.txt `
    --environment production `
    --name API_KEY `
    --secret
```

devops-gitpilot prompts for the secret value interactively.

The `--secret` flag selects secret management; without it, devops-gitpilot manages variables.

### GitHub environments

**Create an environment:**

```powershell
devops-gitpilot environment create `
    --owner your-org `
    --repos-file repos.txt `
    --name production
```

**Delete an environment:**

```powershell
devops-gitpilot environment delete `
    --owner your-org `
    --repos-file repos.txt `
    --name production
```

Preview environment deletion by adding `--dry-run`.

## Safety

devops-gitpilot is designed with safe bulk execution in mind.

- Use `--dry-run` to preview supported operations before making changes.
- Destructive operations include confirmation prompts unless confirmation is explicitly skipped.
- Use a dedicated GitHub token with only the permissions needed.
- Review the repository list carefully before running bulk operations.
- Avoid passing sensitive values directly through command-line arguments.

## Technology stack

- Python
- Typer
- HTTPX
- GitHub REST API
- PyNaCl
- Pytest
- Ruff
- uv

## Development

Synchronize the development environment:

```powershell
uv sync
```

Run tests:

```powershell
uv run pytest
```

Run lint checks:

```powershell
uv run ruff check .
```

View CLI help:

```powershell
uv run devops-gitpilot --help
```

## Roadmap

Upcoming priorities:

- Branch protection management.
- GitHub repository rulesets.
- Improved validation and error handling.
- Release management and automation.
- PyPI distribution.

## Contributing

Contributions, bug reports, and feature suggestions are welcome.

Please see [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.

## License

devops-gitpilot is licensed under the MIT License. See [LICENSE](LICENSE) for details.

---

**devops-gitpilot â€” Making GitHub organization management repeatable, scalable, and safer.**
