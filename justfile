run:
    uv sync --group dev
    uv run pre-commit install --hook-type pre-commit
    uv run python manage.py runserver 127.0.0.1:8000

# Install once on macOS: brew install gitleaks
secrets:
    gitleaks git . --pre-commit --redact --config .gitleaks.toml
    gitleaks git . --log-opts=HEAD --redact --config .gitleaks.toml

install-hooks:
    uv sync --group dev
    uv run pre-commit install --hook-type pre-commit
