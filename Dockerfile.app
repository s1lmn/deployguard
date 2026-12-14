FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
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
