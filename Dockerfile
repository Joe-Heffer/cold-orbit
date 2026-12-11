# Container image for the Cold Orbit command line, published to GitHub Packages
# (ghcr.io) by .github/workflows/container.yml. See docs/releases.md.
#
# The project is installed in place (editable), because the engine finds config/ and
# maps/ relative to its source tree.
FROM python:3.12-slim-bookworm

RUN pip install --no-cache-dir uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, so the layer is reused when only the source changes.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

COPY src ./src
COPY config ./config
COPY maps ./maps
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:$PATH"
WORKDIR /work
ENTRYPOINT ["cold-orbit"]
CMD ["--help"]
