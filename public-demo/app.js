"use strict";
const $ = id => document.getElementById(id);
const labels = {
  ru: {
    local:"Демо без доступа к серверу", reset:"Сбросить", lang:"Switch to English",
    intro:"Учебная ситуация / Заказы магазина", title:"Из какой копии восстановить заказы?",
    lead:"Сейчас 14:30. Проверьте, какие данные можно вернуть, если новая копия повреждена.",
    settings:"Настройки расчёта", limit:"Допустимый возраст копии", latest:"Последняя копия",
    damaged:"Повреждена", ok:"Цела", clock:"Сбой часов", min:"мин", copies:"Три точки восстановления",
    instant:"На 14:30 UTC", time:"Снимок", age:"Возраст", state:"Проверка",
    invalid:"Ошибка проверки", future:"Дата в будущем", too_old:"Слишком старая", eligible:"Подходит",
    inside:"Выбрана", plan:"Решение оператора", stop:"Нет подходящей копии",
    whyStop:"При лимите в 5 минут старые копии не подходят. Увеличьте лимит до 15 минут и сравните риск.",
    whyClock:"Время новой копии ещё не наступило. Сверьте часы. При лимите 5 минут другие копии слишком старые.",
    before:"Выбрать", unavailable:"Выбор недоступен", chosen:"Выбрана копия", option:"Подходит копия",
    last:"Последняя копия прошла проверку.", fallback:"Новую копию использовать нельзя. Переход на предыдущую требует вашего решения.",
    note:"Выбор действует только в этой вкладке.", from:"Изменения после", missing:"могут отсутствовать.",
    caution:"Только расчёт. База не подключена, восстановление не запускается.", download:"Скачать план · JSON",
    within:"Отметка на шкале: лимит", evidence:"Что произошло на стенде", release:"Релиз", failure:"Отказ копии", restore:"Восстановление",
    releaseText:"Nginx перевёл трафик на v2 за 252,4 мс. Все 8 проб успешны. Следующая, неисправная версия проверку не прошла, на линии осталась v2.",
    failureText:"В отдельном опыте из последней копии убрали один байт. Проверка архива остановила восстановление. Более старая копия не была выбрана автоматически.",
    restoreText:"После явного выбора предыдущего снимка в отдельной PostgreSQL проверили 10 000 заказов и два файла. Контрольные суммы совпали. Время учения: 0,093 с.",
    foot:"Верхний блок моделирует ситуацию на вымышленных данных. Журнал ниже него описывает завершённые локальные проверки, не гарантии доступности."
  },
  en: {
    local:"Offline demo · no server access", reset:"Reset", lang:"Переключить на русский",
    intro:"Recovery exercise / Store orders", title:"Which backup can we recover from?",
    lead:"It’s 14:30. Find out which data can be recovered when the latest backup fails its integrity check.",
    settings:"Recovery conditions", limit:"Maximum backup age", latest:"Latest backup",
    damaged:"Damaged", ok:"Intact", clock:"Clock drift", min:"min", copies:"Three recovery points",
    instant:"As of 14:30 UTC", time:"Snapshot", age:"Age", state:"Check",
    invalid:"Integrity failed", future:"Future timestamp", too_old:"Too old", eligible:"Eligible",
    inside:"Selected", plan:"Operator decision", stop:"No eligible backup",
    whyStop:"With a five-minute limit, both older backups are too old. Try 15 minutes and compare the risk.",
    whyClock:"The latest timestamp is in the future. Verify the clock. Other backups exceed five minutes.",
    before:"Choose", unavailable:"No selection available", chosen:"Selected", option:"Eligible",
    last:"The latest backup passed.", fallback:"The newest snapshot cannot be used. An earlier backup requires a deliberate choice.",
    note:"Your decision stays in this tab.", from:"Changes after", missing:"may be missing.",
    caution:"Planning only. No database connection or restore command.", download:"Download plan · JSON",
    within:"Scale marker: limit", evidence:"Recorded lab results", release:"Release", failure:"Failed backup", restore:"Recovery",
    releaseText:"Nginx switched to v2 in 252.4 ms. All eight probes succeeded. A subsequent unhealthy release was blocked and v2 stayed active.",
    failureText:"In a separate drill, one byte was removed from the newest snapshot. Verification stopped the restore without silently choosing an older file.",
    restoreText:"With an older backup explicitly selected, a separate PostgreSQL database returned 10,000 orders and two files. Checksums matched. Drill time: 0.093 s.",
    foot:"The planner uses fictional data. The log describes completed local experiments, not uptime or recovery guarantees."
  }
};
let language = "ru", limit = 5, condition = "damaged", chosen = false, log = "release";
function setText(id, value) { $(id).textContent = value; }
function pressed(button, on) { button.setAttribute("aria-pressed", String(on)); }
function build(tag, name, value) {
  const node = document.createElement(tag);
  node.className = name;
  if (value) node.textContent = value;
  return node;
}
function showLog() {
  const l = labels[language];
  for (const button of $("log-options").children) pressed(button, button.id === log);
  setText("log-text", l[log + "Text"]);
  setText("source", log === "release" ? "20:11:08 UTC · evidence/pipeline.jsonl" :
    "21:19:31 UTC · evidence/recovery-window.json");
}
function render() {
  const l = labels[language];
  document.documentElement.lang = language;
  document.title = "DeployGuard / " + l.title;
  document.querySelectorAll("[data-i]").forEach(node => { node.textContent = l[node.dataset.i]; });
  setText("lang", language === "ru" ? "EN" : "RU");
  $("lang").setAttribute("aria-label", l.lang);
  const plan = decide(limit, condition);
  const copy = plan.proposed;
  for (const b of $("windows").children) {
    b.textContent = b.dataset.min + " " + l.min;
    pressed(b, Number(b.dataset.min) === limit);
  }
  for (const b of $("statuses").children) pressed(b, b.dataset.mode === condition);
  $("rows").replaceChildren(...plan.candidates.map(item => {
    const picked = chosen && item === copy;
    const row = build("li", "row " + item.state + (picked ? " picked" : ""));
    const age = build("div", "age mono", (item.age < 0 ? "+" : "") + Math.abs(item.age) + " " + l.min);
    const scale = build("div", "scale limit-" + limit);
    scale.append(build("span", "bar age-" + Math.abs(item.age)));
    scale.setAttribute("aria-hidden", "true");
    age.append(scale);
    row.append(build("strong","mono",item.time), age, build("span","state", picked ? l.inside : l[item.state]));
    return row;
  }));
  setText("legend", l.within + " " + limit + " " + l.min);
  $("plan").dataset.tone = !copy ? "stop" : chosen ? "chosen" : "ask";
  setText("verdict", copy ? (chosen ? l.chosen : l.option) + " " + copy.time : l.stop);
  setText("details", copy ?
    (chosen ? l.note : plan.fallback ? l.fallback : l.last) + " " + l.from + " " + copy.time + " " + l.missing :
    condition === "future" ? l.whyClock : l.whyStop);
  $("choose").disabled = !copy;
  $("choose").hidden = chosen;
  $("download").hidden = !chosen;
  setText("choose", copy ? l.before + " " + copy.time : l.unavailable);
  showLog();
}
for (const b of $("windows").children) b.onclick = () => {
  const value = Number(b.dataset.min);
  if (limit !== value) { limit = value; chosen = false; render(); }
};
for (const b of $("statuses").children) b.onclick = () => {
  if (condition !== b.dataset.mode) { condition = b.dataset.mode; chosen = false; render(); }
};
for (const b of $("log-options").children) b.onclick = () => { log = b.id; showLog(); };
$("lang").onclick = () => { language = language === "ru" ? "en" : "ru"; render(); };
$("reset").onclick = () => { limit = 5; condition = "damaged"; chosen = false; log = "release"; render(); };
$("choose").onclick = () => {
  if (!decide(limit, condition).proposed) return;
  chosen = true;
  render();
  $("download").focus({preventScroll:true});
};
$("download").onclick = () => {
  const plan = decide(limit, condition);
  if (!chosen || !plan.proposed) return;
  const report = { exercise: "synthetic", as_of_utc: "14:30", ...plan, selected: plan.proposed.time, restore_executed: false };
  const link = document.createElement("a");
  link.download = "deployguard-exercise.json";
  link.href = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type:"application/json"}));
  link.click();
  const url = link.href;
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
render();
