run:
    uv sync --group dev
    uv run python manage.py runserver 127.0.0.1:8000
