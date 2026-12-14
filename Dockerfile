FROM python:3.12.16-alpine3.25@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7
# Apply Alpine security updates available when building the lab artifact.
RUN apk upgrade --no-cache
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
