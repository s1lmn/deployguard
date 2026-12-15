# Трассировка P0

**Local real** — наблюдалось в Linux-процессах. **CI verified** — выполнено в GitHub Actions. **Adapter unverified** — интеграция описана и статически проверена, но этот хост её не исполнял. Фактические числа: [отчёт](TEST_REPORT.md).

| ID | Реализация | Проверка и статус |
|---|---|---|
| DG-01 / A1 | [Ansible](ops/ansible/bootstrap.yml), [локальный bootstrap](deployguard/core.py) | [Повтор](scripts/bootstrap-test.sh) и два up: Local real. Установка пакетов, пользователь и UFW VM не проверены |
| DG-02 | [CI](.github/workflows/ci.yml), [dispatch](.github/workflows/release.yml), [манифест](deployguard/release.py) | [Локальный CI](scripts/check.sh) прошёл. Hosted native/Compose, image build и Trivy — CI verified; remote approval — Adapter unverified |
| DG-03 / A2 | [Фиксированное API](deployguard/app.py), [Nginx](deployguard/runtime.py), [Compose](ops/compose.lab.yaml) | [Лог](evidence/pipeline.jsonl): v1, v2, повтор, отказ broken. Native Local real, Docker CI verified |
| DG-04 / A3 | [Rollback](deployguard/release.py), [SQL](ops/schema.sql) | [Интеграция](tests/live.py): состояние совпало; несовместимость блокируется. Local real |
| DG-05 | [Проверки](deployguard/monitor.py), [метрики](scripts/metrics.py) | [Grafana](evidence/screenshots/05-grafana.png) — Local real. TLS не настроен; статус контейнеров — CI verified, опциональная Grafana в Compose не запускалась |
| DG-06 / A4 | transition + локальный sink | [Unit](tests/test_controls.py): grace/cooldown, [учения](deployguard/cli.py): отказ и recovery. Local real |
| DG-07 / A6 | [Конверт, verify и retention](deployguard/backup.py) | [Проверка обрезанной копии](tests/live.py), принудительный порог диска. Local real |
| DG-08 / A5 | [Отдельная БД](deployguard/db.py), [drill](deployguard/backup.py) | Контроль 10 000 строк и файлов Local real. Длительное расписание не наблюдалось |
| DG-09 | [Readiness](deployguard/monitor.py) | 12 проверок; TLS N/A. [Снимок](evidence/report.json) |
| DG-10 / A7 | [GET API](deployguard/dashboard.py), [UI](deployguard/ui), [ограниченный образ](Dockerfile) | [Маршруты и модель](tests/test_controls.py), [Chromium](tests/browser.py): Local real. Контейнерный UI CI verified; границы доступа проверены по сборке и конфигурации, это не пентест |

Дополнение 15.12: DG-07/A6 — [проверки целостности каталога](tests/test_recovery.py); DG-08/A5 — [сравнение девяти сценариев](tests/test_public_demo.py); DG-10/A7 — [отдельное демо без доступа к хосту](public-demo/) и [браузерный сценарий](tests/demo_browser.py). Снимки в браузерном упражнении синтетические.
