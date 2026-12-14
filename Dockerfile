FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, in their own layer: they change far less often than the
# code, so editing a router does not reinstall litellm. --locked fails rather
# than silently resolving something other than what uv.lock pins.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# The application, then the data it reads. corpus/documents is excluded by
# .dockerignore, so this copies the notices and the crafted cases only.
COPY core ./core
COPY routers ./routers
COPY schemas ./schemas
COPY services ./services
COPY main.py profile.json ./
COPY corpus ./corpus

# The evaluation travels with the image on purpose: a score you cannot
# reproduce where the thing runs is a claim, not a measurement.
COPY eval_cases.json run_eval.py judge.py ./

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000
CMD ["fastapi", "run", "main.py", "--host", "0.0.0.0", "--port", "8000"]
