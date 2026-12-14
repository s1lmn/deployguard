FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /viewer
COPY requirements-ui.txt .
RUN python -m pip install --require-hashes --no-cache-dir -r requirements-ui.txt
COPY deployguard/__init__.py deployguard/schema.py deployguard/dashboard.py ./deployguard/
COPY deployguard/ui/ ./deployguard/ui/
COPY evidence/report.json ./evidence/report.json
ENV PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","deployguard.dashboard:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-server-header","--no-proxy-headers","--limit-concurrency","32"]
