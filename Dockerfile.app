FROM python:3.12.16-alpine3.25@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7
# Apply Alpine security updates available when building the lab artifact.
RUN apk upgrade --no-cache
WORKDIR /service
COPY requirements-app.txt .
RUN python -m pip install --require-hashes --no-cache-dir -r requirements-app.txt
COPY deployguard/__init__.py deployguard/app.py ./deployguard/
ARG RELEASE
RUN case "$RELEASE" in v1|v2|broken) true ;; *) exit 1 ;; esac
ENV DG_VERSION=$RELEASE PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","deployguard.app:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-server-header","--no-proxy-headers","--limit-concurrency","32"]
