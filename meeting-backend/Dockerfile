FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /bin/uv
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    HF_HOME=/models \
    WHISPER_DEVICE=cpu

WORKDIR /app

# Dependencies in their own layer: rebuilt only when the lock file changes
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# Whisper, Smart Turn and Piper download here on first start; mount a volume to keep them
VOLUME /models
EXPOSE 8080
WORKDIR /app/src
CMD ["/app/.venv/bin/python", "main.py"]
