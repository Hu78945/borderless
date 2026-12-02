FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --no-dev
ENV PATH=/app/.venv/bin:$PATH
EXPOSE 8000
# Migrate, (re)seed the synthetic demo data, serve.
CMD ["sh", "-c", "alembic upgrade head && python -m borderless.seed && uvicorn --factory borderless.main:create_app --host 0.0.0.0 --port 8000"]
