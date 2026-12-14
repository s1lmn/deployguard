# DeployGuard

**Стенд релизов и восстановления на одном Linux-хосте.** Через Nginx идут запросы к Orders API. Кандидат должен ответить на health check, вернуть известный заказ и открыть HTML-страницу. Если хотя бы одна проверка не проходит, маршрутизация не меняется. Учебный магазин и все данные синтетические.

[Видео · 69 с](evidence/demo.mp4) · [Реальный лог](evidence/pipeline.jsonl) · [Замеры](TEST_REPORT.md) · [Как повторить](RUNBOOK.md) · [English](#english)

![Снимок стенда DeployGuard](evidence/screenshots/01-overview.png)

## Посмотреть за одну команду

```sh
docker compose up --build
```

Откройте **http://127.0.0.1:17420**. Это просмотрщик *уже измеренного* локального прогона, не подключение к серверу. Доступны пять разделов, переключение RU/EN, точные значения, манифесты и скачивание очищенного JSON. Нет паролей, регистрации, внешних ключей, удалённого запуска и доступа к Docker. Для первой сборки нужен интернет. Остановка: `docker compose down`.

Если Docker нет, с Python 3.12:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-ui.txt
.venv/bin/python -m uvicorn deployguard.dashboard:app --host 127.0.0.1 --port 17420 --no-access-log
```

## Выполнить реальный прогон

[Подготовьте Linux](RUNBOOK.md#native) с PostgreSQL 17, Nginx и Python. Остановите просмотрщик: полный стенд использует тот же порт. В отдельном чистом checkout от обычного пользователя:

```sh
./dg exercise --confirm TEST-LAB
```

Команда сама запускает сервисы, проверяет v1 → v2, повтор, отказ broken и возврат на v1. Она **намеренно ненадолго останавливает собственный Orders API**, фиксирует оповещение и восстановление, делает две шифрованные копии и поднимает отдельную БД для проверки. Это не инструмент для чужих серверов. Остановить без потери данных: `./dg down`. Режим Docker и ручное согласование: [runbook](RUNBOOK.md#compose).

| Проверка из приложенного прогона | Наблюдение |
|---|---|
| Переключение v1 → v2 | 252,4 мс, 0 ошибок в 8 пробах. Самый длинный интервал 42,19 мс |
| Неисправная версия | Отклонена; через Nginx осталась v2 |
| Ручной откат | v1, 374,09 мс; строки БД не изменились |
| Учебный отказ | 1,208 с до первого alert, затем одно recovery |
| Отдельная БД | 10 000 строк и 2 файла, контрольные суммы совпали |
| RTO / возраст копии | 0,224 с / 0,115 с. Это не гарантия RPO на сутки |

Доля успешных проб включает запланированный отказ и не равна производственному uptime. PostgreSQL, Nginx, Prometheus и Grafana проверены как локальные процессы. В [GitHub Actions](https://github.com/s1lmn/deployguard/actions/runs/49384368274) прошли нативный и контейнерный E2E, а также сборка и Trivy для четырёх образов проекта. Развёртывание по SSH и применение firewall не проводились. [Все ограничения](LIMITATIONS.md).

### Из чего состоит проект

- [Архитектура и ADR](ARCHITECTURE.md) · [Матрица требований](REQUIREMENTS.md) · [План](PLAN.md)
- [Локальные операции и инциденты](RUNBOOK.md) · [Безопасность](SECURITY.md) · [Компоненты и лицензии](DEPENDENCIES.md)
- [Сценарий показа](DEMO.md) · [API панели](evidence/openapi.json) · [API заказов](evidence/orders-openapi.json)
- [Релизы](evidence/screenshots/02-releases.png) · [Восстановление](evidence/screenshots/03-recovery.png) · [375 px](evidence/screenshots/04-mobile.png) · [Grafana](evidence/screenshots/05-grafana.png)

## English

DeployGuard is a single-host, synthetic deployment and disaster-recovery lab. Run `docker compose up --build` and open http://127.0.0.1:17420, then select **EN**. This starts only a read-only viewer with captured evidence. No credentials or cloud services are required. The separate [native exercise](RUNBOOK.md#native) stages two releases behind Nginx, rejects an unhealthy build, tests a compatible rollback and verifies an encrypted PostgreSQL restore in a disposable database. The checked-in measurements are observations, not an SLA. GitHub Actions verified the Compose lab and strict scans for all four project images. Privileged host provisioning and remote dispatch still require an isolated host validation.
