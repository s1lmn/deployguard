# Эксплуатация только изолированного стенда

Для просмотра готового результата достаточно [README](README.md). Не запускайте лабораторию рядом с production. Два режима используют одни порты, запускать одновременно нельзя. Данные создаются в скрытой папке `.deployguard` внутри checkout. Команды не читают `.env`: переменные из [.env.example](.env.example) задаются через export. Пароли и ключ шифрования создаются автоматически (0600).

## Native

Debian 13, непривилегированный локальный пользователь, Python 3.12/3.13, стабильные пакеты PostgreSQL 17 и Nginx. На отдельной VM установку пакетов выполняет администратор. Не переводите сервисы на внешние интерфейсы.

```sh
sudo apt-get update
sudo apt-get install python3-venv postgresql-17 postgresql-client-17 nginx git nodejs
export PATH="/usr/lib/postgresql/17/bin:/usr/sbin:$PATH"
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
./dg up
./dg probe
```

На Debian пакеты могут запустить системные экземпляры с обычными портами. Они не используются. Стенд занимает loopback 17420 (панель), 17421 (Nginx), 17422/23/24 (staging), 17425 (PostgreSQL), опционально 17426/27 (Grafana/Prometheus). Перезапуск `./dg up` не пересоздаёт заказы и ключи.

```sh
./dg deploy v2
curl -fsS http://127.0.0.1:17421/healthz
./dg deploy broken             # ожидается код 2, причина unhealthy
./dg rollback
./dg backup
./dg verify
./dg drill
./dg audit
./dg down
```

Вместо последовательности `./dg exercise --confirm TEST-LAB` выполняет также инвалидирование тестового сервиса и проверяет восстановление. Остановка `./dg down` сохраняет данные. Для нового native-стенда только после остановки: `./dg reset-demo --confirm ARCHIVE` переименовывает старую директорию, не удаляет архивы. Требуется другая свободная площадка при нехватке места. Для CI в **новой копии**:

```sh
. .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.txt
python -m playwright install chromium
scripts/check.sh --exercise
```

Допускается `DG_CHROMIUM` с абсолютным путём к установленному совместимому Chromium. Сценарий откажется работать с существующим стендом: он временно меняет признак версии схемы в собственной синтетической БД и проверяет повреждённый экземпляр новой копии. `scripts/check.sh` без флага выполняет только проверки исходников и отчёта.

## Compose

На выделенной VM с Docker Engine ≥28, без прямой маршрутизации к контейнерам и с Docker Compose v2 вместо нативных демонов установите Python и те же зависимости runner. В чистом checkout:

```sh
export DG_ENGINE=compose
./dg up
./dg exercise --confirm TEST-LAB
docker compose -p dg-isolated-lab -f ops/compose.lab.yaml --profile metrics up -d prometheus grafana
```

Режим запоминается: используйте тот же export во всех терминалах. Не запускайте `ops/compose.lab.yaml` целиком без runner. Он создаёт локальные секреты, проверяет ID контейнера и генерирует конфигурацию edge до запуска. `./dg down` сохраняет volume. Повторный checkout на том же Docker daemon не создаёт новый кластер с тем же именем: для отдельного опыта используйте новую VM. Не удаляйте volume как средство устранения ошибки.

### Ansible и доступ

Роль [dg_host](ops/ansible/roles/dg_host/tasks/main.yml) изменяет пользователя, пакеты, UFW и Docker. Только на новой Debian 13 VM с консольным доступом, SSH по ключу **на 22/tcp**, известным и сверенным вне сети host key, без посторонних сервисов. Сначала проверить inventory и diff. Никогда не ставьте флаг подтверждения на рабочем хосте.

```sh
ansible-playbook -i inventory.ini ops/ansible/bootstrap.yml --syntax-check
# В inventory.ini группа [lab], один выделенный адрес и административный пользователь с ключом.
ansible-playbook -i inventory.ini ops/ansible/bootstrap.yml -e dg_accept_isolated_host=true
ansible-playbook -i inventory.ini ops/ansible/bootstrap.yml -e dg_accept_isolated_host=true
```

Проверить отсутствие изменений на втором проходе, `ufw status` и привязки портов отдельно. Локальная безопасная часть роли: `scripts/bootstrap-test.sh`. Оператор размещает проверенную копию репозитория в `/srv/deployguard/repo`, создаёт там `.venv` и выполняет `DG_ENGINE=compose ./dg up`. Пользователь deploy в группе docker обладает привилегиями уровня root на этой VM. Ключ CI отдельный, запись authorized_keys ограничивается `restrict,command="/srv/deployguard/operations/dispatch"` перед публичным ключом. Отключить парольный вход, не использовать этот ключ для обычной сессии.

Для [ручного переключения](.github/workflows/release.yml) создать environment **isolated-lab** с обязательным reviewer, запретом самоутверждения и веткой main. Поместить туда `DG_LAB_HOST`, `DG_LAB_KEY` и заранее сверенную строку `DG_KNOWN_HOSTS`. Только после проверки включить repository variable `DG_ENABLE_LAB=yes`. Пайплайн не загружает новый код на VM: он допускает четыре фиксированных действия при совпадении чистого commit хоста и GitHub SHA. Перед сменой commit оператор обязан собрать актуальные слоты заново через up. Отказ broken намеренно завершает job ошибкой.

### Мониторинг и расписание

Во втором терминале: `./dg watch`; остановка Ctrl+C. Переключение и дамп удерживают эксклюзивный lock, в этот момент watch пропускает замеры и отступает с jitter. Смотреть UTC-время последней пробы; в Grafana есть возраст наблюдения. Для Linux с локальными бинарниками Prometheus и Grafana: выставить `DG_GRAFANA_HOME` на корень дистрибутива с conf/defaults.ini и запустить `python scripts/metrics.py`. Открыть http://127.0.0.1:17426/d/deployguard-lab . Anonymous Viewer только на loopback. Это отдельный сервис, не публичный сайт.

Для Compose подготовлены [юниты systemd](ops/systemd). После проверки путей и прав администратор может установить их в /etc/systemd/system, затем выполнить `systemctl daemon-reload` и `systemctl enable --now deployguard-watch.service deployguard-backup.timer`. Таймер 00:00 и 12:00 UTC + до 60 с случайной задержки. Проверить `systemctl list-timers deployguard-backup.timer`, журнал двух реальных срабатываний, возраст копий и сделать drill. 12 часов — плановый период, не фактическое RPO.

### Реакция на инцидент

- **Нет ответа:** проверить локально `./dg probe`, `./dg audit` и вкладку «Сервисы». Контролируемая остановка только собственного приложения: `./dg stop-app --confirm TEST-LAB`, затем `./dg start-app`. Убедиться в одном recovered в закрытом `private/notifications.jsonl` или публичной панели.
- **Смена прервалась:** `./dg reconcile` возвращает маршрут к последней зафиксированной рабочей версии. Не удалять pending вручную. При коде 2 смотреть reason: incompatible означает, что нужна новая совместимая сборка без автоматического отката БД.
- **Повреждение или дефицит диска:** остановить retention, не удалять последнюю валидную копию. Сохранить оригиналы. Проверить `./dg verify` и затем `./dg drill`. Неизвестный файл нельзя передать в pg_restore через CLI. Для переноса хранить зашифрованный .dgenc и совпадающий backup manifest вместе, а ключ `private/archive` — отдельно в защищённом хранилище. Автовыгрузки и автоматического переноса в работающую БД нет.
- **Снимок не читается:** при недоступной или неверной структуре панель выдаёт 503. Сверить создателя снимка и версии, а не открывать весь приватный каталог viewer. Не публиковать внутренние логи.
