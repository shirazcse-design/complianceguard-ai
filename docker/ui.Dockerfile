# ComplianceGuard AI review UI (PROPOSED demo deployment; synthetic data only).
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN useradd --create-home --uid 10001 appuser
COPY pyproject.toml README.md ./
COPY requirements/constraints.txt requirements/constraints.txt
COPY complianceguard/ complianceguard/
COPY data/ data/
RUN pip install -c requirements/constraints.txt ".[app,ml]"
USER 10001
EXPOSE 8501
CMD ["streamlit", "run", "complianceguard/app/ui.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", "--browser.gatherUsageStats=false"]
