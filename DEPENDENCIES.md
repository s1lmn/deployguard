# Проверенные компоненты

Закреплены версии, контрольные суммы и транзитивные зависимости: [viewer](requirements-ui.txt), [orders](requirements-app.txt), [runner](requirements.txt), [QA](requirements-dev.txt). Обновление: менять .in, затем для каждого файла `uv pip compile --generate-hashes --universal --python-version 3.12 requirements.in -o requirements.txt` с соответствующим именем и повторить проверки.

- MIT: FastAPI, Pydantic, pydantic-core, annotated-types, annotated-doc, anyio, h11, typing-inspection.
- BSD-3-Clause: uvicorn, click, idna, psutil, pycparser, Starlette. cffi: MIT-0. typing-extensions: PSF-2.0.
- cryptography: Apache-2.0 OR BSD-3-Clause. psycopg и psycopg-binary: LGPL-3.0-only. Состав бинарных wheel проверять отдельно перед их перераспространением.
- Python — PSF; Nginx — BSD-2-Clause; PostgreSQL — PostgreSQL License. Docker Compose, Prometheus и Playwright — Apache-2.0. Grafana OSS — AGPL-3.0. Ansible Core — GPL-3.0-or-later. Ruff и mypy — MIT.
- Теги базовых контейнеров закреплены ссылками на digest в [Compose](ops/compose.lab.yaml) и Dockerfile. Тестовые образы собираются локально, их ID записываются в manifest при контейнерном запуске. Контейнерный Python использует Alpine 3.25 с применением обновлений из официальных репозиториев на сборке. Фиксация digest базового образа и хешей wheel не делает apk-репозиторий замороженным; фиксируйте ID фактической сборки и повторяйте скан. В репозиторий не включены бинарники сторонних сервисов.
- Официальные справочники: [Actions](https://docs.github.com/en/actions), [Ansible](https://docs.ansible.com/), [Compose](https://docs.docker.com/compose/), [Prometheus](https://prometheus.io/docs/), [Grafana](https://grafana.com/docs/grafana/latest/). Нет внешнего платного API или требуемой подписки для демо.
