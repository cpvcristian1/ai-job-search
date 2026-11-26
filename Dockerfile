FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8931 \
    AUTOJOB_BIND=0.0.0.0 \
    AUTOJOB_AI_MODE=api_only

WORKDIR /app

# Core tools used by Typst templates / PDF verification if present
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/job_scraper /app/profile /app/cv /app/reports /app/company_research /app/.opencode/dashboard/jobs

EXPOSE 8931

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; p=os.environ.get('PORT','8931'); urllib.request.urlopen(f'http://127.0.0.1:{p}/api/health', timeout=4)" || exit 1

CMD ["python", ".opencode/dashboard/server.py", "--no-browser"]
