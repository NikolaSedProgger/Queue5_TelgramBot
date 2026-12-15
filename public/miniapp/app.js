const tg = window.Telegram?.WebApp;
tg?.ready(); tg?.expand();
const params = new URLSearchParams(location.search);
const token = tg?.initDataUnsafe?.start_param || params.get("tgWebAppStartParam") || params.get("token");
const initData = tg?.initData || "";
if (tg) {
  tg.setHeaderColor?.("secondary_bg_color");
  tg.setBackgroundColor?.("bg_color");
}
const root = document.getElementById("queues");
const notice = document.getElementById("notice");
const subtitle = document.getElementById("subtitle");

async function request(path, options={}) {
  const response = await fetch(path, { ...options, headers: {
    "Content-Type":"application/json", "X-Telegram-Init-Data":initData, ...(options.headers||{})
  }});
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Не удалось выполнить запрос");
  return data;
}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function person(p,i){return `<div class="person"><span class="num">${i}</span><span class="name">${esc(p.display_name)}</span></div>`;}
function render(data){
  subtitle.textContent = data.can_join ? "Выберите очередь и своё место." : "Запись пока закрыта или ожидает открытия.";
  notice.hidden = true;
  root.innerHTML = data.queues.map(q=>{
    const first = q.first.map((p,i)=>person(p,i+1)).join("") || '<div class="empty">Пока никто не записался</div>';
    const main = q.main.map((p,i)=>person(p,i+4)).join("") || '<div class="empty">Основная очередь пуста</div>';
    let actions = "";
    if(q.mine) actions = `<div class="actions"><button class="btn danger" data-action="leave" data-id="${q.id}">Выйти из очереди</button></div><div class="mine">✓ Вы записаны</div>`;
    else if(q.can_join) actions = `<div class="actions">${q.first_open?`<button class="btn" data-action="first" data-id="${q.id}">В первую тройку</button>`:""}<button class="btn secondary" data-action="main" data-id="${q.id}">В основную очередь</button></div>`;
    else actions = `<div class="closed">${q.status!=="active"?"Запись закрыта":(!data.can_join?"Ожидайте открытия записи":"Первая тройка закрыта")}</div>`;
    return `<article class="queue"><h2>${esc(q.name)}</h2><div class="section-title">Первая тройка</div>${first}<div class="section-title">Основная очередь</div>${main}${actions}</article>`;
  }).join("");
  root.querySelectorAll("button[data-action]").forEach(b=>b.addEventListener("click",()=>act(b)));
}
async function load(){
  if(!token || !initData){notice.hidden=false;notice.textContent="Откройте Mini App через кнопку в сообщении Telegram.";return;}
  try{render(await request(`/api/state?token=${encodeURIComponent(token)}`));}
  catch(e){notice.hidden=false;notice.textContent=e.message;}
}
async function act(button){
  button.disabled=true;
  try{await request("/api/action",{method:"POST",body:JSON.stringify({action:button.dataset.action,queue_id:button.dataset.id})});await load();}
  catch(e){notice.hidden=false;notice.textContent=e.message;button.disabled=false;}
}
load();
document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
setInterval(() => { if (!document.hidden) load(); }, 5000);
