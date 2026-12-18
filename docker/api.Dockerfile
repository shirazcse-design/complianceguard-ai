# ComplianceGuard AI API (PROPOSED demo deployment; synthetic data only).
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN useradd --create-home --uid 10001 appuser
COPY pyproject.toml README.md ./
COPY requirements/constraints.txt requirements/constraints.txt
COPY complianceguard/ complianceguard/
COPY data/ data/
RUN pip install -c requirements/constraints.txt ".[app,ml,mcp,azure,observability]"
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
# The module builds the app lazily with seeded demo cases; secrets arrive as env vars (Key Vault).
CMD ["uvicorn", "complianceguard.app.api:app", "--host", "0.0.0.0", "--port", "8000"]
