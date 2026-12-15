# DeployGuard · материалы для eloshkarev.ru

**RU / Выпуск обновлений и проверка восстановления заказов**

Магазину важно не отправить покупателя на сломанную версию и заранее знать, из какой копии можно вернуть данные. На учебном стенде я отделил доступную только для чтения панель от локального управления, проверил переключение Nginx, отказ кандидата и восстановление PostgreSQL. Когда последняя копия повреждена, оператор видит риск потери более свежих изменений и сам выбирает допустимый снимок. В отдельной базе сверены 10 000 тестовых заказов и два файла. Это демонстрация инженерного подхода, не гарантия сроков восстановления для другой нагрузки.

**EN / Safer releases and order recovery**

A storefront needs to keep customers off a broken release and know which backups can be trusted. I separated the read-only dashboard from the local runner, tested Nginx traffic switching and restored PostgreSQL in a disposable database. A corrupt backup stops recovery until an operator reviews the risk of losing newer changes and explicitly selects an earlier copy. The drill verified 10,000 synthetic orders and two files. These are lab findings, not a production SLA.

**Кнопка:** «Выбрать резервную копию» / “Compare recovery points”. Перенесите содержимое [public-demo/](public-demo/) отдельно; стартовая страница `index.html`. Никаких сервисов разворачивать не нужно. Два языка интерфейса, решение в памяти, кнопка сброса. Для полноэкранного показа на телефоне открывайте самостоятельной страницей.

**Обложка:** [планировщик](evidence/screenshots/06-planner.png) · [375 px](evidence/screenshots/07-planner-mobile.png). Alt: «Сравнение трёх резервных копий магазина при лимите 15 минут» / “Three store snapshots evaluated against a 15-minute limit”.

**Второй экран:** [работающий локальный стенд](evidence/screenshots/02-releases.png) · [восстановление](evidence/screenshots/03-recovery.png) · [Grafana](evidence/screenshots/05-grafana.png). [Видео, 69 с](evidence/demo.mp4) · [код](https://github.com/s1lmn/deployguard) · [подтверждения и границы](TEST_REPORT.md).

**Стек:** Linux · Python · PostgreSQL · Nginx · Prometheus · Grafana · Docker Compose · GitHub Actions.
