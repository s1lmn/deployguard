/* Local, read-only report explorer. Only enumerated fields and validated numbers
   enter templates. No user-supplied HTML or external assets. */
"use strict";
const root = document.querySelector("#root");
let lang = localStorage.getItem("dg-lang") === "en" ? "en" : "ru";
let report = null;
let pending = false;
const t = (ru, en) => lang === "ru" ? ru : en;
const last = a => a.at(-1);
const num = (x, n=2) => x == null ? "—" : x.toLocaleString(t("ru-RU","en-US"),{maximumFractionDigits:n});
const ms = n => n == null ? "—" : num(n)+" "+t("мс","ms");
const sec = n => n == null ? "—" : num(n,3)+" "+t("с","s");
const date = x => new Date(x).toLocaleDateString(t("ru-RU","en-GB"),{day:"2-digit",month:"short",year:"numeric",timeZone:"UTC"});
const time = x => x.slice(11,19);
const exact = x => x.slice(11,23);
const rev = a => [...a].reverse();
const sections = () => ({
  overview:t("Обзор","Overview"),
  releases:t("Релизы","Releases"),
  incidents:t("Инциденты","Incidents"),
  backups:t("Восстановление","Recovery"),
  audit:t("Аудит","Audit")
});
const paths = {
 overview:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
 releases:"m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5",
 incidents:"M2 12h5l3-8 4 16 3-8h5",
 backups:"M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2",
 audit:"M12 2 3 5v6c0 5 4 9 9 11 5-2 9-6 9-11V5zM8 12l3 3 5-6",
 download:"M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
 refresh:"M3 11a9 9 0 1 1 2 7M3 5v6h6",
 lock:"M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3",
 right:"M5 12h14m-6-6 6 6-6 6",
 clock:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2",
 check:"m5 12 4 4 10-10",
 stop:"M6 6l12 12M6 18 18 6",
 levels:"M4 20v-5m5 5V9m6 11V4m5 16V7",
 list:"M8 6h12M8 12h12M8 18h12M3 6h.5M3 12h.5M3 18h.5",
 server:"M3 4h18v6H3zM3 14h18v6H3zM6 7h1M6 17h1",
 db:"M4 6c0-5 16-5 16 0s-16 5-16 0v12c0 5 16 5 16 0V6M4 12c0 5 16 5 16 0",
 bolt:"m13 3-10 11h8l-1 7 11-12h-9z",
 code:"m8 6-6 6 6 6m8-12 6 6-6 6M14 3l-4 18",
 info:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 11v5M12 8h.01",
};
const icon = (key,size=18) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[key]}"/></svg>`;
const badge = (value,kind="ok") => `<span class="badge ${kind}"><i></i>${value}</span>`;
const empty = () => `<p class="empty">${t("В этом снимке пока нет данных.","This snapshot has no data yet.")}</p>`;
const link = id => `<a class="more" href="#${id}">${t("Подробнее","Details")}${icon("right",15)}</a>`;
const head = (title,aside="") => `<header class="panel-title"><h2>${title}</h2>${aside}</header>`;
const panel = (title,body,aside="",cls="") => `<section class="card ${cls}">${head(title,aside)}${body}</section>`;
const metric = (label,value,note,symbol) => `<div class="stat"><div>${icon(symbol,17)}${label}</div><strong>${value}</strong><small>${note}</small></div>`;
const note = text => `<div class="notice">${icon("info")}<span>${text}</span></div>`;
const tabular = (columns,rows) => rows.length ? `<div class="table-wrap" role="region" aria-label="${columns.join(', ')}" tabindex="0"><table><thead><tr>${columns.map(c=>`<th>${c}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(c=>`<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : empty();
const status = d => d.status==="active" ? badge(t("Выпущен","Promoted")) : d.status==="unchanged" ? badge(t("Без изменений","No change"),"neutral") : d.status==="blocked" ? badge(t("Отклонён","Rejected"),"bad") : badge(t("Возврат","Reverted"),"warn");
const reasons = () => ({
 initial:t("Первый выпуск","Initial rollout"), promotion:t("Переключение Nginx","Nginx switched"),
 manual:t("Ручной откат","Manual rollback"), unhealthy:t("Проверка /healthz не пройдена","Failed /healthz"),
 incompatible:t("Несовместимая схема БД","Incompatible DB schema"),postcheck:t("Проблема после переключения","Failed post-check"),unchanged:t("Версия уже активна","Version already active"),reconciled:t("Сверено","Reconciled")
});
function chart(samples){
 if (!samples.length) return empty();
 const values=samples.map(s=>s.latency_ms);
 const max=Math.max(1,Math.ceil(Math.max(...values)*1.18));
 const x=i=>samples.length===1 ? 308 : 31 + 565*i/(samples.length-1);
 const y=i=>144 - 124*values[i]/max;
 const grid=[0,.25,.5,.75,1].map(f=>{
  const top=144-124*f;
  return `<path d="M31 ${top} H596" class="gridline"/><text x="22" y="${top+3}" text-anchor="end">${num(max*f,1)}</text>`;
 }).join("");
 const line=values.map((v,i)=>[x(i),y(i)].join(",")).join(" ");
 const dots=samples.map((s,i)=>`<circle class="${s.ok?"point":"point fail"}" cx="${x(i)}" cy="${y(i)}" r="${s.ok?3.3:4.5}"><title>${exact(s.at)} · ${ms(s.latency_ms)} · ${s.ok?"OK":t("Сбой","Failed")}</title></circle>`).join("");
 const failed=samples.map((s,i)=>s.ok?"":`<line class="failure" x1="${x(i)}" x2="${x(i)}" y1="18" y2="144"/>`).join("");
 return `<div class="chart"><svg viewBox="0 0 610 156" role="img" aria-label="${t("Задержка по порядку замеров, в миллисекундах","Latency by observation, milliseconds")}">
  <defs><linearGradient id="area" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="#7460fc" stop-opacity=".23"/><stop offset="100%" stop-color="#7460fc" stop-opacity=".01"/></linearGradient></defs>
  ${grid}${failed}<polygon points="${x(0)},144 ${line} ${x(values.length-1)},144" fill="url(#area)"/><polyline points="${line}" class="line"/>${dots}
  </svg>
  <div class="axis"><span>${exact(samples[0].at)}</span><span>${t("Замеры по порядку","Sample order")} · UTC</span><span>${exact(last(samples).at)}</span></div>
  <div class="uptime" aria-label="${t("Результаты проверок","Probe results")}">${samples.map(s=>`<i class="${s.ok?"":"miss"}" title="${exact(s.at)} · ${s.ok?"OK":t("Отказ","Error")}"></i>`).join("")}</div>
  <div class="legend"><span><i></i>${t("Успешно","Success")} · ${samples.filter(s=>s.ok).length}</span><span><i class="miss"></i>${t("Сбой","Failed")} · ${samples.filter(s=>!s.ok).length}</span></div>
  <details><summary>${t("Значения замеров","Observation values")}</summary>${tabular(["UTC",t("Релиз","Release"),t("Ответ","Latency"),"CPU","RAM",t("Диск","Disk")],samples.map(s=>[exact(s.at),s.version||"—",ms(s.latency_ms),num(s.cpu_pct)+"%",num(s.ram_pct)+"%",num(s.disk_pct)+"%"]))}</details>
 </div>`;
}
function resources(s){
 if(!s)return empty();
 return `<div class="resources">${[["CPU",s.cpu_pct],["RAM",s.ram_pct],[t("Диск","Disk"),s.disk_pct]].map(([name,v])=>`<div class="res"><div><span>${name}</span><b>${num(v)}%</b></div><progress aria-label="${name}" value="${v}" max="100"></progress></div>`).join("")}
 <div class="pair"><span>${t("Свободно","Free space")}</span><b>${num(s.free_mb/1024,1)} GiB</b></div>
 <div class="pair"><span>TLS</span><b>${s.tls_days===null?t("Не настроен","Not configured"):num(s.tls_days)+t(" дн."," days")}</b></div></div>`;
}
function services(s){
 if(!s)return empty();
 const names={edge:"Nginx",dashboard:"DeployGuard",v1:"Orders v1",v2:"Orders v2",db:"PostgreSQL",broken:"Orders broken"};
 return `<div class="service-list">${Object.entries(names).map(([key,name])=>{
  const on=s.services[key],standby=key==="broken"&&!on;
  return `<div class="pair"><span>${icon(key==="db"?"db":key==="edge"?"server":key==="dashboard"?"overview":"code",16)}${name}${key===report.active?` <small>${t("трафик","traffic")}</small>`:""}</span>${badge(standby?t("Остановлен","Stopped"):on?t("Работает","Running"):t("Недоступен","Down"),standby?"neutral":on?"ok":"bad")}</div>`;
 }).join("")}</div>`;
}
function overview(){
 const r=report,samples=r.samples,s=last(samples),d=last(r.drills),passed=samples.filter(s=>s.ok).length;
 const rate=samples.length ? num(100*passed/samples.length,1)+"%" : "—";
 const stats=`<section class="card stats">
  ${metric(t("Активный релиз","Active release"),r.active||"—","Orders API","releases")}
  ${metric(t("Доступность","Availability"),rate,`${passed} ${t("из","of")} ${samples.length} ${t("проверок","checks")}`,"incidents")}
  ${metric(t("Задержка","Latency"),ms(s?.latency_ms),"GET /healthz","bolt")}
  ${metric(t("Время восстановления","Restore time"),sec(d?.rto_s),d?.success?t("RTO · сверка пройдена","RTO · data verified"):t("RTO · нет сверки","RTO · not verified"),"backups")}</section>`;
 const dep=rev(r.deployments).slice(0,5).map(e=>[`<span class="mono">${time(e.at)}</span>`,`<b>${e.version}</b>`,reasons()[e.reason],status(e)]);
 return stats+`<div class="split">
  ${panel(t("Задержка ответа","Response latency"),chart(samples.slice(-60)),`<span class="muted">${t("мс","ms")} · ${Math.min(60,samples.length)} ${t("точек","points")}</span>`)}
  ${panel(t("Ресурсы хоста","Host resources"),resources(s),icon("levels"))}</div>
  <div class="split lower">${panel(t("Последние выпуски","Release history"),tabular(["UTC",t("Версия","Version"),t("Событие","Event"),t("Статус","Status")],dep),link("releases"))}
  ${panel(t("Сервисы","Services"),services(s),link("audit"))}</div>`;
}
function releases(){
 const list=rev(report.deployments).map(d=>{
  const release=rev(report.releases).find(m=>m.artifact===d.artifact&&m.at<=d.at);
  return `<article class="event"><header><div><span class="mono">${exact(d.at)} UTC</span>
      <h3>${d.previous||"∅"} → ${d.version} <span>${reasons()[d.reason]}</span></h3></div>${status(d)}</header>
    <div class="detail-grid">
     <div><small>Commit</small><code>${release?.commit?.slice(0,9)||"—"}</code></div>
     <div><small>Smoke</small>${d.smoke.toUpperCase()}</div>
     <div><small>${t("Переключение","Switch")}</small>${ms(d.switch_ms)}</div>
     <div><small>${t("Сбоев / проб","Failures / probes")}</small>${d.probes?`${d.failed_probes} / ${d.probes}`:"—"}</div>
    </div>
    <details><summary>${t("Манифест и точность замера","Manifest and measurement resolution")}</summary>
    <p>${release?.image||"—"} · ${t("Схема","Schema")} ${release?.min_schema||"—"}–${release?.max_schema||"—"}</p>
    <p>SHA-256: <code>${d.artifact}</code></p><p>Git: <code>${release?.commit||"—"}</code></p>
    ${release?.image_id?`<p>Image: <code>${release.image_id}</code></p>`:""}
    <p>${t("Наблюдаемый простой","Observed interruption")}: ${ms(d.outage_ms)} · ${t("Макс. интервал","Max gap")}: ${ms(d.resolution_ms)}</p></details>
  </article>`;
 }).join("");
 return note(t("Отчёт показывает пробы во время переключения. Ноль ошибок не исключает перерыв между пробами.","Probes were taken during each switch. Zero observed failures does not rule out a gap between probes."))+panel(t("Журнал выпусков","Deployment log"),list||empty(),badge(`${report.deployments.length}`,"neutral"));
}
function incidents(){
 const rows=rev(report.incidents).map(e=>`<article class="event incident"><div class="signal ${e.event==="recovered"?"good":""}">${icon(e.event==="recovered"?"check":"incidents")}</div><div>
 <small>${date(e.at)} · ${exact(e.at)} UTC</small><h3>${({opened:t("Нет ответа от приложения","Application unavailable"),reminder:t("Сбой продолжается","Still unavailable"),recovered:t("Доступ восстановлен","Service recovered")})[e.event]}</h3>
 <span>GET /healthz · ${num(e.failed_checks)} ${t("сбоев","failures")} · ${sec(e.duration_s)}</span></div></article>`).join("");
 return `<div class="split">${panel(t("Хронология","Timeline"),rows||empty(),badge(t("Локальные уведомления","Local alerts"),"neutral"))}
 ${panel("Runbook",`<ol><li>${t("Проверьте версию и последнюю пробу в обзоре.","Check the version and latest sample on Overview.")}</li><li>${t("Сверьте состояние Nginx, приложения и БД.","Compare Nginx, app and DB status.")}</li><li>${t("На стенде запустите только остановленное приложение. Для неудачного выпуска сначала проверьте совместимость схемы.","Only restart the stopped lab service. Check schema compatibility before rollback.")}</li><li>${t("Убедитесь, что пришло одно уведомление о восстановлении.","Verify one recovery notification.")}</li></ol>`)}</div>
 ${note(t("Интервал проверки","Check interval")+": "+sec(report.interval_s)+" · Grace: "+sec(report.grace_s)+" · Cooldown: "+sec(report.cooldown_s))}`;
}
function backups(){
 const d=last(report.drills);
 const stats=d?`<section class="card stats">${metric("RTO",sec(d.rto_s),t("Цель ≤ 15 мин","Target ≤ 15 min"),"clock")}${metric("RPO",sec(d.rpo_s),t("Возраст копии","Snapshot age"),"backups")}${metric(t("Строк","Rows"),num(d.rows),t("Отдельная БД","Separate DB"),"db")}${metric(t("Файлов","Files"),num(d.files),"AES-256-GCM","lock")}</section>`:"";
 const checks = d?`<div class="checks">${[[t("Изолированная БД","Isolated database"),d.isolated],[t("Суммы SHA-256","SHA-256 sums"),d.checksums],[t("Чтение заказа","Read an order"),d.read_test]].map(([label,v])=>badge(label,v?"ok":"bad")).join("")}</div>`:"";
 const history=rev(report.drills).map(d=>[exact(d.at),`<code>${d.backup}</code>`,sec(d.rto_s),sec(d.rpo_s),d.success?badge(t("Успех","Passed")):badge(t("Сбой","Failed"),"bad")]);
 const copies=rev(report.backups).map(b=>`<article class="event"><header><div><small>${date(b.at)} · ${exact(b.at)} UTC</small><h3><code>${b.id}</code></h3></div>${badge(({ok:t("Проверена","Verified"),invalid:t("Ошибка","Invalid"),expired:t("Удалена по сроку","Expired")})[b.verify],b.verify==="invalid"?"bad":b.verify==="ok"?"ok":"neutral")}</header>
 <div class="meta">${num(b.bytes/1024,1)} KiB · ${num(b.rows)} ${t("строк","rows")} · ${b.files} ${t("файла","files")}</div>
 <details><summary>SHA-256</summary>${[["AES-GCM",b.sha256],["PostgreSQL",b.data_sha256],[t("Файлы","Files"),b.files_sha256]].map(([key,value])=>`<p>${key}: <code>${value}</code></p>`).join("")}</details></article>`).join("");
 return stats+panel(t("Проверки восстановления","Restore drills"),checks+tabular(["UTC",t("Копия","Snapshot"),"RTO","RPO",t("Статус","Status")],history))+note(t("RPO здесь равен возрасту снимка на момент учебного восстановления. Это не подтверждение суточного расписания.","RPO is the snapshot age at drill start, not evidence of a functioning daily schedule."))+panel(t("Резервные копии","Backup history"),copies||empty());
}
function audit(){
 const latest=last(report.audits);
 if(!latest)return panel(t("Готовность","Readiness"),empty());
 const advice={
 health:["Health check","Сверить GET /healthz и активную версию.","Compare GET /healthz with active version."],
 disk:[t("Диск","Disk"),"Проверить объём архива до следующего дампа.","Check space before the next dump."],
 memory:["RAM","Сверить лимиты памяти и нагрузку.","Check memory limits and load."],
 tls:["TLS","Локальный HTTP. Для TLS проверить срок сертификата.","Local HTTP. For TLS check certificate expiry."],
 permissions:[t("Права","Permissions"),"Файлы ключей доступны только владельцу.","Key files must be owner-only."],
 backup:[t("Возраст копии","Backup age"),"Сверить последний verify и таймер копирования.","Check last verify and backup timer."],
 restore:["RTO","Проверить контрольные суммы и время восстановления.","Review checksums and restore time."],
 schema:[t("Схема БД","DB schema"),"Не откатывать несовместимую версию.","Never roll back to an incompatible version."],
 routing:[t("Маршрут","Routing"),"Сравнить версию Nginx с журналом выпуска.","Match the Nginx route against release history."],
 config:[t("Настройки","Settings"),"Сверить конфигурацию с шаблоном.","Compare configuration to template."],
 cpu:["CPU","Сопоставить нагрузку с фоновыми задачами.","Compare host load to running jobs."],
 services:[t("Сервисы","Services"),"Проверить приложение, прокси, панель и БД.","Check application, proxy, viewer and database."]
 };
 const levels={ok:t("Норма","OK"),warning:t("Внимание","Warning"),critical:t("Критично","Critical"),not_applicable:t("Не применимо","N/A")};
 const units={disk:" MiB",memory:"%",cpu:"%",tls:t(" дн."," d"),restore:t(" с"," s"),backup:t(" с"," s")};
 const rows=latest.findings.map(f=>{
 const value=typeof f.value==="boolean"?(f.value?"✓":"×"):f.value==null?"—":num(f.value,3)+(units[f.key]||"");
 return [advice[f.key][0],badge(levels[f.level],({ok:"ok",warning:"warn",critical:"bad",not_applicable:"neutral"})[f.level]),value,t(advice[f.key][1],advice[f.key][2])];
 });
 return panel(t("Готовность стенда","Lab readiness"),tabular([t("Объект","Check"),t("Статус","Status"),t("Замер","Value"),t("Рекомендация","Recommendation")],rows),`<small>${time(latest.at)} UTC</small>`)+note(t("Аудит ничего не исправляет автоматически. Показаны значения последней проверки.","Audit does not change configuration. Values are from the latest check."));
}
function display(){
 const r=report;
 const routes=sections();
 const key=location.hash.slice(1);
 const selected=Object.hasOwn(routes,key)?key:"overview";
 const s=last(r.samples);
 document.documentElement.lang=lang;
 document.title=routes[selected]+" · DeployGuard";
 const current=s?badge(s.ok?t("Доступен","Healthy"):t("Сбой","Down"),s.ok?"ok":"bad"):badge(t("Нет проб","No probes"),"neutral");
 const job=last(r.jobs);
 const stage=job?.status==="running"?note(t("Выполняется локальная операция: ","Local job running: ")+job.action):"";
 const views={overview,releases,incidents,backups,audit};
 root.innerHTML=`<a href="#main" class="skip">${t("К содержимому","Skip to content")}</a>
 <aside>
  <a class="brand" href="#overview"><img alt="" src="/logo.svg"><span>DeployGuard</span></a>
  <div class="project"><div class="mark">${icon("server",19)}</div><div><strong>Orders API</strong><small>${r.mode==="native"?"Native":"Docker"} · Linux</small></div></div>
  <nav aria-label="${t("Разделы","Sections")}">${Object.entries(routes).map(([id,name])=>`<a href="#${id}" ${id===selected?'aria-current="page"':""}>${icon(id,19)}${name}</a>`).join("")}</nav>
  <div class="bottom"><span>${icon("lock",15)}${t("Только чтение","Read only")}</span><small>DeployGuard · v1.0</small></div>
 </aside>
 <main id="main" tabindex="-1">
  <header class="top"><div><span class="label">LAB / 01</span><span class="muted">${t("Синтетические данные","Synthetic data")}</span></div>
   <div class="tools"><button id="lang" aria-label="${t("Switch to English","Переключить на русский")}">${t("EN","RU")}</button>
   <button id="refresh" title="${t("Обновить отчёт","Refresh report")}" aria-label="${t("Обновить отчёт","Refresh report")}">${icon("refresh",17)}</button>
   <a class="download" download="deployguard-report.json" href="/report.json">${icon("download",17)}${t("Скачать JSON","Export JSON")}</a></div>
  </header>
  <div class="content"><header class="page-head"><div><h1>${routes[selected]}</h1>${current}</div><p>${t("Снимок","Snapshot")} · ${date(r.generated_at)} · ${time(r.generated_at)} UTC</p></header>
  ${stage}${views[selected]()}
  <footer>${icon("lock",14)}${t("Учебный стенд · Снимок только для чтения","Synthetic lab · Read-only snapshot")}</footer>
  </div></main>`;
 root.setAttribute('aria-busy','false');
 document.querySelector('#lang').onclick=()=>{lang=t("en","ru"); localStorage.setItem("dg-lang",lang);display();document.querySelector('#lang').focus()};
 document.querySelector('#refresh').onclick=()=>load(true);
 document.querySelector('.skip').onclick=event=>{event.preventDefault();document.querySelector('main').focus()};
 document.querySelector('nav [aria-current]').scrollIntoView({block:'nearest',inline:'nearest'});
}
async function load(refocus=false){
 if(pending)return;
 pending=true;
 const b=document.querySelector('#refresh');
 if(b)b.disabled=true;
 root.setAttribute("aria-busy","true");
 try{
  const response=await fetch('/report.json',{cache:'no-store',signal:AbortSignal.timeout(8000)});
  if(!response.ok)throw new Error();
  report=await response.json();
  display();
  if(refocus)document.querySelector('#refresh').focus();
 }catch{
  root.innerHTML=`<section class="error"><img src="/logo.svg" alt=""><h1>${t("Отчёт недоступен","Report unavailable")}</h1><p role="alert">${t("Проверьте соединение или дождитесь формирования снимка.","Check your connection or wait for the snapshot.")}</p><button id="retry">${t("Повторить","Retry")}</button></section>`;
  root.setAttribute("aria-busy","false");
  document.querySelector("#retry").onclick=()=>load();
 }finally{pending=false}
}
window.addEventListener("hashchange",()=>{if(report&&!pending){display();window.scrollTo(0,0);document.querySelector('main').focus({preventScroll:true})}});
load();
