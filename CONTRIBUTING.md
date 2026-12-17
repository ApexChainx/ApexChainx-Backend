# Contributing to ApexChainx

First off, thank you for considering contributing to ApexChainx! It's people like you that make ApexChainx such a great tool for service operators managing SLA compliance and outage resolution.

## 🌊 Participating in Stellar Wave

ApexChainx is part of the [Stellar Wave Program](https://www.drips.network/wave/stellar)! If you're here from the Wave:

1. **Browse Issues**: Look for issues tagged with `Stellar Wave`
2. **Apply to Work**: Comment on the issue you want to work on
3. **Get Assigned**: Wait for a maintainer to assign you
4. **Submit PR**: Create a pull request when ready

**Important**: Only one contributor per issue. First to apply and get assigned gets the work.

## 🤝 Ways to Contribute

There are many ways to contribute to ApexChainx:

- **Report bugs** and issues
- **Suggest new features** or enhancements
- **Fix bugs** and implement features
- **Improve documentation**
- **Write tests** to increase coverage
- **Review pull requests**
- **Help answer questions** in discussions

## 🚀 Getting Started

### Prerequisites

**For Frontend (apexchainx-fe):**
- Node.js 18.x or higher
- npm or yarn
- Git
- Freighter wallet (for Stellar features)

**For Backend (apexchainx-be):**
- Python 3.11 or higher
- pip and virtualenv
- Git

**For Smart Contracts (apexchainx-contracts):**
- Rust and Cargo
- Soroban CLI
- Stellar CLI

### ☁️ Codespaces Onboarding (recommended — zero local setup)

The fastest way to contribute is via [GitHub Codespaces](https://github.com/features/codespaces).
A pre-configured dev container starts a Python 3.11 environment with PostgreSQL 15 and Redis 7
already running. You can be ready to run tests in under 60 seconds.

#### Step 1 — Open a Codespace

1. **Fork** the repository on GitHub (click the **Fork** button on the repo page).
2. On your fork, click **Code → Codespaces → Create codespace on main**.  
   GitHub will build the container using `.devcontainer/devcontainer.json`.

#### Step 2 — Wait for postCreate to finish

The `postCreateCommand` runs automatically:

```bash
pip install -e .
# waits for Postgres to be ready, then:
alembic upgrade head
```

You will see a ✅ in the terminal when it is done.

#### Step 3 — Run the welcome check

```bash
make welcome
```

This installs all dev dependencies, verifies the app imports cleanly, and runs the full test suite.
A clean run confirms your environment is working end-to-end.

#### Step 4 — Pick an issue and create your branch

```bash
# Sync with upstream first
git fetch upstream
git checkout -b fix/your-issue-description upstream/main
```

#### Tips for Codespaces

| Task | Command |
|------|---------|
| Install/refresh deps | `pip install -e ".[dev]"` |
| Run linter | `make lint` |
| Run type checker | `make typecheck` |
| Run tests | `make test` |
| Run all quality gates | `make ci` |
| Start the API | `uvicorn app.main:app --reload` |
| Apply migrations | `make migrate` |

Port `8000` is forwarded automatically — the Swagger UI is available at the **Ports** tab.

---

### Fork and Clone

1. **Fork the repository** on GitHub
2. **Clone your fork** locally:
   ```bash
   git clone https://github.com/YOUR_USERNAME/apexchainx-fe.git
   # or
   git clone https://github.com/YOUR_USERNAME/apexchainx-be.git
   # or
   git clone https://github.com/YOUR_USERNAME/apexchainx-contracts.git
   ```
3. **Add upstream remote**:
   ```bash
   git remote add upstream https://github.com/ApexChainx/ApexChainx-Backend.git
   ```

### Setup Development Environment

**Frontend:**
```bash
cd apexchainx-fe
npm install
cp .env.example .env.local
# Edit .env.local with your config
npm run dev
```

**Backend:**
```bash
cd apexchainx-be
python3 -m venv .venv
source .venv/bin/activate
# On Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your config
alembic upgrade head

# Seed the dev database with synthetic data
python -m app.cli.seed --outages 100 --devices 20 --payments 50 --seed 42

# Or clear existing data first (idempotent)
python -m app.cli.seed --force --outages 100 --devices 20 --payments 50 --seed 42

uvicorn app.main:app --reload
```

### Pre-commit Setup

This project uses [ruff](https://docs.astral.sh/ruff/) for fast linting and formatting.

```bash
pip install pre-commit
pre-commit install
```

Now `ruff check --fix` and `ruff format` run automatically on every commit.

**Smart Contracts:**
```bash
cd apexchainx-contracts
# Install Soroban CLI if you haven't
cargo install --locked soroban-cli
# Build contracts
make build
# Run tests
make test
```

## 📝 Development Workflow

### 1. Create a Branch

Always create a new branch for your work:

```bash
git checkout -b feature/wallet-integration
# or
git checkout -b fix/payment-bug
# or
git checkout -b docs/stellar-guide
```

**Branch naming convention:**
- `feature/description` - New features
- `fix/description` - Bug fixes
- `docs/description` - Documentation
- `test/description` - Adding tests
- `refactor/description` - Code refactoring

### 2. Make Your Changes

- Write clean, readable code
- Follow the project's code style (see below)
- Add tests for new functionality
- Update documentation as needed
- Keep commits focused and atomic

### 3. Test Your Changes

**Frontend:**
```bash
npm run test
npm run lint
npm run type-check
```

**Backend:**
```bash
pytest
pytest -v
pytest --cov=app --cov-report=html
ruff check app/     # lint (replaces flake8)
ruff format app/    # format (replaces black)
mypy app/           # type-check
python scripts/lint_migrations.py  # migration raw-SQL lint
```

**Smart Contracts:**
```bash
cargo test
cargo clippy -- -D warnings
```

### 4. Commit Your Changes

We follow [Conventional Commits](https://www.conventionalcommits.org/):

```bash
git commit -m "feat: add wallet balance display"
git commit -m "fix: resolve payment timeout issue"
git commit -m "docs: update stellar integration guide"
git commit -m "test: add unit tests for SLA calculator"
```

**Commit message format:**
```
<type>: <description>

[optional body]

[optional footer]
```

**Types:**

Scope is optional but encouraged: `feat(sla): add bulk recompute endpoint`

- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation changes
- `style`: Code style changes (formatting, semicolons, etc.)
- `refactor`: Code refactoring without behaviour change
- `test`: Adding or updating tests
- `chore`: Maintenance tasks
- `perf`: Performance improvements
- `ci`: CI/CD configuration changes

### 5. Push and Create Pull Request

```bash
git push origin feature/wallet-integration
```

Then open a pull request on GitHub with:
- **Clear title** following conventional commit format (keep under 70 characters)
- **Description** of what you changed and why
- **Screenshots** (for UI changes)
- **Testing notes** (how you tested the changes)
- **Related issue**: `Closes #123` or `Fixes #456`

### Backend checks that match CI

Pull requests run `.github/workflows/pr.yml` on Python 3.11 with PostgreSQL 16. Run the same steps before pushing:

```bash
pip install -e ".[dev]"
ruff check app tests
ruff format --check app tests
mypy app
python scripts/lint_migrations.py
python scripts/lint_test_filenames.py
alembic upgrade head
ENVIRONMENT=test CELERY_TASK_ALWAYS_EAGER=true USE_REDIS_RATE_LIMITER=false \
  pytest tests --ignore=tests/benchmarks --ignore=tests/chaos --ignore=tests/properties
```

CI also sets `SECRET_KEY`, `WEBHOOK_SECRET_ENCRYPTION_KEY`, `DATABASE_URL` and `WEBHOOK_URL_VALIDATOR_BYPASS=true`.
The property, benchmark and chaos suites run nightly, not on pull requests.

**Branches and pull requests**

- Branch from `main` with a prefix such as `feat/`, `fix/` or `docs/`; never push to `main` directly.
- Link the issue with `Closes #<number>` and say what you did not run or test.
- A schema change needs an Alembic migration ([alembic/README.md](alembic/README.md)).
- A new setting must be added to `.env.example`, or `tests/test_env_example_completeness.py` fails.

## 🎨 Code Style Guidelines

### Frontend (TypeScript/React)

- Use **TypeScript** for all new files
- Follow **React hooks** best practices
- Use **functional components** over class components
- Use **Tailwind CSS** for styling (no inline styles)
- Use **shadcn/ui** components when available
- **Extract reusable logic** into custom hooks
- **PropTypes or TypeScript interfaces** for all components

**Example:**
```typescript
import { useState } from 'react';
import { Button } from '@/components/ui/button';

interface WalletConnectProps {
  onConnect: (publicKey: string) => void;
}

export function WalletConnect({ onConnect }: WalletConnectProps) {
  const [connected, setConnected] = useState(false);
  
  // Component logic here
  
  return (
    <Button onClick={handleConnect}>
      {connected ? 'Disconnect' : 'Connect Wallet'}
    </Button>
  );
}
```

### Backend (Python/FastAPI)

- Follow **PEP 8** style guide
- Use **type hints** for all functions
- Write **docstrings** for all public functions
- Use **async/await** for I/O operations
- **Pydantic models** for request/response validation
- **Dependency injection** for services
- **Environment variables** for configuration

**Example:**
```python
from fastapi import APIRouter, Depends, HTTPException
from app.models.payment import PaymentCreate, PaymentResponse
from app.services.stellar.payment_service import PaymentService
from app.api.deps import get_current_user

router = APIRouter()


@router.post("/payments", response_model=PaymentResponse)
async def create_payment(payment: PaymentCreate, current_user=Depends(get_current_user)) -> PaymentResponse:
    """
    Create a new payment transaction on Stellar network.

    Args:
        payment: Payment details including amount and destination
        current_user: Currently authenticated user

    Returns:
        PaymentResponse with transaction hash and status

    Raises:
        HTTPException: If payment creation fails
    """
    service = PaymentService()
    result = await service.create_payment(payment)
    return result
```

### Smart Contracts (Rust/Soroban)

- Follow **Rust best practices**
- **Document all public functions**
- Use **proper error handling**
- **Test all functions** thoroughly
- Keep **gas costs** in mind
- Use **clippy** for linting

**Example:**
```rust
#[contractimpl]
impl SLAContract {
    /// Calculate SLA result for an outage
    /// 
    /// # Arguments
    /// * `outage_id` - Unique identifier for the outage
    /// * `severity` - Severity level (Critical, High, Medium, Low)
    /// * `mttr_minutes` - Mean time to repair in minutes
    /// 
    /// # Returns
    /// SLAResult containing status and payment information
    pub fn calculate_sla(
        env: Env,
        outage_id: Symbol,
        severity: Severity,
        mttr_minutes: u32,
    ) -> SLAResult {
        // Implementation here
    }
}
```

## ✅ Pull Request Guidelines

### Before Submitting

- [ ] Code follows the style guidelines
- [ ] Self-review completed
- [ ] Tests added/updated and passing
- [ ] Documentation updated
- [ ] No console.log or print statements
- [ ] Environment variables in .env.example
- [ ] Breaking changes clearly documented

### PR Description Template

```markdown
## Description
Brief description of the changes

## Type of Change
- [ ] Bug fix
- [ ] New feature
- [ ] Breaking change
- [ ] Documentation update

## Related Issue
Closes #123

## Testing
- [ ] Unit tests added/updated
- [ ] Integration tests added/updated
- [ ] Manual testing completed

## Checklist
- [ ] Code follows style guidelines
- [ ] Self-review completed
- [ ] Documentation updated
- [ ] Tests pass locally

## Screenshots (if applicable)
[Add screenshots here]

## Additional Notes
Any additional information for reviewers
```

### For Stellar Wave Contributors

Include in your PR description:
- **Testnet transaction hashes** (for blockchain features)
- **Video/GIF** of feature working (for UI changes)
- **Performance metrics** (if relevant)
- **Time spent** on the issue (optional)

## 🧪 Testing Guidelines

### Frontend Tests

```bash
# Run all tests
npm run test

# Run tests in watch mode
npm run test:watch

# Run with coverage
npm run test:coverage
```

**Test structure:**
```typescript
import { render, screen, fireEvent } from '@testing-library/react';
import { WalletConnect } from './WalletConnect';

describe('WalletConnect', () => {
  it('should connect to Freighter wallet', async () => {
    render(<WalletConnect onConnect={jest.fn()} />);
    
    const button = screen.getByText('Connect Wallet');
    fireEvent.click(button);
    
    // Assertions here
  });
});
```

### Backend Tests

```bash
# Run all tests
pytest

# Reject lookalike / leftover test file names (also runs in CI)
python scripts/lint_test_filenames.py

# Run specific test file
pytest tests/test_payment_service.py

# Run with coverage
pytest --cov=app --cov-report=html
```

**Test structure:**
```python
import pytest
from app.services.stellar.payment_service import PaymentService


@pytest.mark.asyncio
async def test_create_payment():
    """Test payment creation on Stellar network"""
    service = PaymentService(network="testnet")

    result = await service.create_payment(source_secret="S...", destination="G...", amount="10.00")

    assert result["status"] == "success"
    assert "tx_hash" in result
```

**One canonical file per subject.** Name a test file after what it tests, and do
not edit a file in place with a trailing marker. `scripts/lint_test_filenames.py`
rejects filenames that end in a leftover marker (`_old`, `_copy`, `_bak`,
`_tmp`, `_final`, `_v2`, a run of repeated characters such as `...238hhh`), two
files whose names normalise to the same stem, and any `test_*.py` that contains
no test function. It runs in CI (`.github/workflows/test-filename-lint.yml`) and
locally in under a second.

### Smart Contract Tests

```bash
# Run tests
cargo test

# Run with output
cargo test -- --nocapture
```

### What CI runs

The `PR` workflow runs tests against Postgres and Redis services, applies every migration to a clean database, and compares the API schema with `docs/openapi.snapshot.json`. After an intentional API change run `make openapi-update` and commit the snapshot.

### Test types and markers

| Scope | Command |
|---|---|
| Unit and integration | `pytest tests --ignore=tests/benchmarks --ignore=tests/chaos --ignore=tests/properties` |
| Needs Postgres | `docker compose up -d postgres && pytest -m postgres` |
| Needs Redis | `docker compose up -d redis && pytest -m redis` |
| Property based | `pytest tests/properties` |
| Benchmarks | `pytest tests/benchmarks` |
| Chaos | `pytest tests/chaos` |

A marked test is skipped, not failed, when its service is unreachable (see `tests/conftest.py`).

## 📚 Documentation Guidelines

- Use **clear, concise language**
- Include **code examples**
- Add **screenshots** for UI features
- Keep **up-to-date** with code changes
- **Link to related docs** where helpful
- Use **Markdown** for formatting

## 🔒 Security Guidelines

**CRITICAL: Security is everyone's responsibility. Follow these guidelines strictly.**

### Secret Management
- **Never commit secrets** (API keys, private keys, passwords, tokens) to version control
- Use **environment variables** or a secrets manager (AWS Secrets Manager, HashiCorp Vault) for sensitive data
- **Never log secrets** or include them in error messages, stack traces, or documentation
- Use **separate secrets** for each environment (dev/staging/prod)
- **Rotate secrets** regularly and immediately after any suspected compromise

### Authentication & Authorization
- Always use **bcrypt** for password hashing (never plaintext or weak hashes)
- Implement **rate limiting** on auth endpoints to prevent brute force attacks
- Use **token rotation** for refresh tokens to detect replay attacks
- Follow the **principle of least privilege** for all API endpoints
- Validate **role-based access** on every protected endpoint

### Input Validation & Sanitization
- **Validate all inputs** using Pydantic models with strict type checking
- Enforce **payload size limits** to prevent abuse (see MAX_REQUEST_BODY_SIZE_BYTES)
- **Sanitize user inputs** before storage or processing
- Use **parameterized queries** for database operations (SQLAlchemy handles this)
- Implement **CORS policies** that restrict allowed origins

### Blockchain & Wallet Security
- **NEVER expose Stellar secret keys** (starting with 'S') in code, logs, or docs
- Only use **public keys** (starting with 'G') for wallet linking and balance queries
- **Separate testnet and mainnet keys** - never reuse across environments
- Use **hardware security modules (HSM)** or secure enclaves for production key storage
- Implement **transaction validation** before submission (amount, destination, asset type)

### Webhook Security
- Always **verify webhook signatures** using HMAC-SHA256 before processing
- Implement **idempotency** to prevent duplicate webhook processing
- Use **HTTPS** for all webhook endpoints
- Validate **webhook payload structure** before acting on events

### Audit Logging (BE-010)
- **Never log sensitive data** (passwords, tokens, secret keys)
- Include **actor attribution** (user ID/email) in all audit events
- Add **correlation IDs** to track requests across services
- Audit logs are **immutable** - never modify or delete audit entries
- Redact sensitive fields automatically using the audit service's sanitization logic

### Code Review Security Checklist
Before approving any PR, verify:
- [ ] No secrets or credentials in code or comments
- [ ] All user inputs are validated and sanitized
- [ ] Auth checks are present on protected endpoints
- [ ] Error messages don't leak sensitive information
- [ ] Dependencies are up-to-date and free of known vulnerabilities
- [ ] Audit logging captures security-relevant events


## 🐛 Reporting Bugs

Use the GitHub issue template and include:

- **Clear title** describing the bug
- **Steps to reproduce** the issue
- **Expected behavior**
- **Actual behavior**
- **Screenshots** (if applicable)
- **Environment details** (OS, browser, versions)
- **Error messages** (full stack trace if possible)
- **For Stellar issues**: Include network (testnet/mainnet) and transaction hash

## 💡 Suggesting Features

Use the GitHub issue template and include:

- **Clear title** describing the feature
- **Problem statement** (what problem does this solve?)
- **Proposed solution**
- **Alternative solutions** considered
- **Additional context** (mockups, examples, etc.)


## 📞 Getting Help

- **GitHub Issues**: For bugs and feature requests
- **Discord**: [Join our server] (link TBD)
- **Stellar Discord**: For Stellar-specific questions

## 📜 License

By contributing to ApexChainx, you agree that your contributions will be licensed under the MIT License.

## 🙏 Thank You!

Your contributions make ApexChainx better for everyone. We appreciate your time and effort!

---

**Happy coding! 🚀**

---

## Common Mistakes to Avoid

- Do not push directly to `main` — all changes must go through a PR
- Do not commit `.env` files — use `.env.example` for documentation
- Do not add floating version ranges to `requirements.txt` — pin exact versions
- Do not put business logic in route handlers — it belongs in services
- Do not expose private keys via API responses or logs
- Do not skip tests — all PRs require passing test suite

---

## Reporting a Bug

When filing a bug report, include:

1. **Steps to reproduce** — the exact sequence of actions
2. **Expected behaviour** — what should have happened
3. **Actual behaviour** — what actually happened
4. **Environment** — Python version, OS, database version
5. **Logs** — relevant error output (redact any secrets)

---

## Proposing a Feature

Before opening a feature request:

1. Check existing issues to avoid duplicates
2. Describe the problem the feature solves — not just the solution
3. Consider the scope: does this belong in the backend, frontend, or contracts?
4. Outline acceptance criteria — what does "done" look like?

---

## Code Review Expectations

- PRs are reviewed within 48 hours on business days
- Address all reviewer comments before requesting re-review
- Use `Resolve conversation` only after the concern is addressed, not to dismiss it
- Breaking changes require explicit sign-off from a maintainer

---

## Documentation-only PRs

PRs that only modify `.md` files do not require test coverage but must:
- Be factually accurate and consistent with the routed runtime
- Not introduce references to legacy module paths or old names
- Follow the same commit convention as code PRs

---

## Test Coverage Expectations

- New service functions must have at least one unit test
- New route handlers must have at least one integration test
- Bug fixes must include a regression test that would have caught the bug
- Tests must pass locally before opening a PR (`pytest tests/`)

---

## Dependency Management

This project uses `pyproject.toml` for declaring dependencies with `pip-tools` for lock file generation.

### One-command bootstrap
```bash
make bootstrap
```

### Updating dependencies
```bash
pip-compile pyproject.toml --generate-hashes > requirements.lock
```

### Installing from lockfile
```bash
pip install -r requirements.lock
```

---

## Database Migration Guidelines

When your PR requires a database change:

1. Create a new migration file under `alembic/versions/` with the next sequential number
2. Name the file descriptively: `NNNN_short_description.py`
3. Include both `upgrade()` and `downgrade()` functions
4. Test the migration with `alembic upgrade head` and `alembic downgrade -1`
5. Include the migration in the same PR as the code that depends on it

---

## Security Review Checklist

Before submitting a PR, verify:

- [ ] No secrets, keys, or credentials in any committed file
- [ ] No private keys exposed via API responses or logs
- [ ] Input validation present on all new endpoints (Pydantic schemas)
- [ ] Authentication required on all protected routes
- [ ] No new floating dependency version ranges
- [ ] `.env.example` updated if new environment variables were added
