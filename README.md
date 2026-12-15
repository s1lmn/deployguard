# DeployGuard · выпуск версий и восстановление заказов

**[Файлы интерактивного демо](public-demo/).** Папку можно открыть через локальный HTTP-сервер или разместить на статическом сайте. Данные вымышленные, перезагрузка сбрасывает сценарий.

**Как обновить магазин, не направив покупателей на сломанную версию? А если последняя копия заказов повреждена?** В этом учебном магазине Nginx оставляет рабочую версию на линии. Для восстановления оператор видит, какая копия ещё годится и сколько изменений он рискует потерять.

**Попробовать без установки:** скачайте [папку демо](public-demo/) вместе с остальным репозиторием и откройте [index.html](public-demo/index.html) в браузере. Поменяйте учебный лимит с 5 на 15 минут и выберите снимок. Страница наглядно покажет, какие изменения могут потеряться. Никаких команд на сервере. [Скриншот](evidence/screenshots/06-planner.png) · [Сценарий](DEMO.md) · [Карточка проекта RU/EN](PORTFOLIO.md).

[Видео · 69 с](https://raw.githubusercontent.com/s1lmn/deployguard/main/evidence/demo.mp4) · [Релизы на экране](evidence/screenshots/02-releases.png) · [Отказ и восстановление в JSON](evidence/recovery-window.json) · [Тесты в GitHub Actions](https://github.com/s1lmn/deployguard/actions/workflows/ci.yml) · [English](docs/README.en.md)

| Ситуация | Что произошло на стенде | Где проверить |
|---|---|---|
| Кандидат не отвечает | На него не направили трафик. Ручной откат совместимой версии сохранил заказы. | [Лог переключения](evidence/pipeline.jsonl) |
| Новая копия повреждена | Обычная попытка остановилась. После явного выбора более ранней копии восстановлены 10 000 заказов и два файла. | [Три попытки](evidence/recovery-window.json) · [Код проверки](tests/live.py) |
| Резерв слишком старый | План не предлагает такой файл, даже если его контрольная сумма верна. | [Тест границы возраста](tests/test_recovery.py) |

Стенд работает на одном хосте с синтетическими данными. Для своего сервиса сначала определите критичный запрос, допустимый возраст данных и критерий безопасного отката. Результат проверки на маленьком наборе не обещает таких же сроков на рабочей базе.

На снимке 20 из 23 проб успешны. Три пришлись на намеренную остановку учебного сервиса. Это не показатель доступности клиентского магазина.

![Панель с результатом завершённого прогона](evidence/screenshots/01-overview.png)

## Посмотреть запись прогона

```sh
git clone https://github.com/s1lmn/deployguard.git
cd deployguard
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

### Если последняя копия повреждена

После создания двух копий на своём стенде запустите `./dg drill --plan --max-age 900`. Эта команда проверит файлы без восстановления БД. Лимит 900 секунд приведён для примера. Предыдущая копия **не выбирается автоматически**: оператор должен подтвердить её ID и допустимый возраст. [Инструкция и коды возврата](RUNBOOK.md#recovery).

### Из чего состоит проект

- [Архитектура и ADR](ARCHITECTURE.md) · [Матрица требований](REQUIREMENTS.md) · [План](PLAN.md)
- [Локальные операции и инциденты](RUNBOOK.md) · [Безопасность](SECURITY.md) · [Компоненты и лицензии](DEPENDENCIES.md)
- [Сценарий показа](DEMO.md) · [API панели](evidence/openapi.json) · [API заказов](evidence/orders-openapi.json)
- [Релизы](evidence/screenshots/02-releases.png) · [Восстановление](evidence/screenshots/03-recovery.png) · [375 px](evidence/screenshots/04-mobile.png) · [Grafana](evidence/screenshots/05-grafana.png)

У репозитория нет общей открытой лицензии. Условия использования кода согласуются отдельно; [лицензии компонентов](DEPENDENCIES.md) относятся к их авторам.

## English

**Try it offline.** Open [public-demo/index.html](public-demo/index.html) from a downloaded checkout. Select EN, change the maximum age from 5 to 15 minutes, choose the 14:18 snapshot and download the exercise plan. The decision stays in your tab and cannot run a restore. The [nine scenarios](tests/test_public_demo.py) match the local Python planner for the supplied checks. [Desktop preview](evidence/screenshots/06-planner.png) · [Mobile](evidence/screenshots/07-planner-mobile.png).

DeployGuard is a single-host, synthetic deployment and disaster-recovery lab. Run `docker compose up --build` and open http://127.0.0.1:17420, then select **EN**. This starts only a read-only viewer with captured evidence. No credentials or cloud services are required. The separate [native exercise](RUNBOOK.md#native) stages two releases behind Nginx, rejects an unhealthy build, tests a compatible rollback and verifies an encrypted PostgreSQL restore in a disposable database. The checked-in measurements are observations, not an SLA. GitHub Actions verified the Compose lab and strict scans for all four project images. Privileged host provisioning and remote dispatch still require an isolated host validation.

If the newest snapshot fails, the drill stops. The [recovery plan](RUNBOOK.md#recovery) checks eligible snapshots against an explicit age limit. An earlier snapshot needs a deliberate choice. [See the failed and recovered attempts](evidence/recovery-window.json).
