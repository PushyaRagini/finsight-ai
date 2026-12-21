# FinSight AI: Streamlit dashboard image.
#   docker build -t finsight-ai .
#   docker run --rm -p 8501:8501 finsight-ai        # demo mode, no keys needed
#   docker run --rm -p 8501:8501 --env-file .env finsight-ai   # live mode with your .env
# Secrets are passed at run time as environment variables; none are baked into the image.

# --- build stage: install locked dependencies with uv -------------------------------------
FROM python:3.12-slim AS build
RUN pip install --no-cache-dir uv==0.11.32
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# dependencies first, so code changes don't invalidate this layer
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --extra postgres --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --extra postgres --no-editable

# --- runtime stage: only the virtual environment, run as a non-root user -------------------
FROM python:3.12-slim
RUN useradd --create-home --uid 10001 finsight
WORKDIR /app
COPY --from=build --chown=finsight:finsight /app/.venv /app/.venv
RUN mkdir -p /app/data && chown finsight:finsight /app/data
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    FINSIGHT_DEMO_MODE=true \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_CLIENT_TOOLBAR_MODE=minimal \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
USER finsight
VOLUME ["/app/data"]
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"
CMD ["finsight", "ui"]
