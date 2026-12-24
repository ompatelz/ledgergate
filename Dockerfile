FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_NO_CACHE=1
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable
ENV PATH=/app/.venv/bin:$PATH LEDGERGATE_DATA=/app/data
# The synthetic ledger is built into the image; only the audit log is written at runtime.
RUN ledgergate setup \
    && useradd --no-create-home --uid 10001 app \
    && chown app /app/data
USER app
EXPOSE 8000
CMD ["ledgergate", "serve", "--host", "0.0.0.0"]
