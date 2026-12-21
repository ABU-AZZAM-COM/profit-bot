"""لوحة تحكم محلية: وارد، مراجعة مهام، مخزون صور، مستخدمون وسحوبات."""

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

import store
from config import DASHBOARD_PORT

app = FastAPI(title="لوحة تحكم البوت")

PAGE = r"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>لوحة تحكم البوت</title>
<style>
  body { font-family: Tahoma, Arial, sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:18px; }
  h1 { margin:0 0 4px; font-size:22px; }
  .sub { color:#94a3b8; font-size:13px; margin-bottom:14px; }
  .tabs button { background:#1e293b; color:#cbd5e1; border:0; padding:9px 14px; border-radius:7px; cursor:pointer; margin-left:5px; }
  .tabs button.active { background:#2563eb; color:#fff; }
  .stats { display:flex; flex-wrap:wrap; gap:10px; margin:14px 0; }
  .stat { background:#1e293b; padding:9px 14px; border-radius:8px; font-size:13px; }
  .card { background:#1e293b; border-radius:10px; padding:13px; margin-bottom:10px; }
  .meta { color:#94a3b8; font-size:12px; margin-bottom:7px; }
  .badge { background:#334155; padding:2px 8px; border-radius:6px; }
  .text { white-space:pre-wrap; margin-bottom:9px; }
  img { max-width:240px; max-height:190px; border-radius:6px; display:block; margin:8px 0; }
  button.act { background:#2563eb; color:#fff; border:0; border-radius:6px; padding:6px 10px; cursor:pointer; margin-left:5px; }
  button.ok { background:#16a34a; }
  button.danger { background:#dc2626; }
  button.warn { background:#d97706; }
  code { background:#334155; padding:2px 6px; border-radius:4px; }
  .hidden { display:none; }
  input, select { background:#0f172a; color:#e2e8f0; border:1px solid #334155; padding:6px; border-radius:6px; }
</style>
</head>
<body>
<h1>لوحة تحكم البوت</h1>
<div class="sub">تحديث تلقائي كل ثانيتين — الوسائط المحلية تُعرض من المجلد media</div>
<div class="tabs">
  <button class="active" data-tab="inbox">الوارد</button>
  <button data-tab="tasks">المهام</button>
  <button data-tab="stock">مخزون الصور</button>
  <button data-tab="users">المستخدمون</button>
  <button data-tab="withdrawals">السحوبات</button>
</div>
<div class="stats" id="stats"></div>

<div id="inbox" class="tab"></div>
<div id="tasks" class="tab hidden">
  <div class="card"><select id="taskStatus" onchange="load()">
    <option value="pending">مهام قيد المراجعة</option>
    <option value="accepted">مهام مقبولة</option>
    <option value="rejected">مهام مرفوضة</option>
    <option value="">كل المهام</option>
  </select></div>
  <div id="tasksList"></div>
</div>
<div id="stock" class="tab hidden"></div>
<div id="users" class="tab hidden"></div>
<div id="withdrawals" class="tab hidden"></div>

<script>
const $ = id => document.getElementById(id);
function esc(s){ return String(s||'').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function mediaUrl(path){
  if(!path) return '';
  const normalized = path.replace(/\\/g,'/');
  if(normalized.startsWith('stock/')){
    return '/media/stock/' + encodeURIComponent(normalized.split('/').pop());
  }
  const name = path.replace(/\\/g,'/').split('/').pop();
  return '/media/' + encodeURIComponent(name);
}
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => {
  document.querySelectorAll('.tabs button').forEach(x => x.classList.remove('active'));
  b.classList.add('active');
  document.querySelectorAll('.tab').forEach(t => t.classList.add('hidden'));
  $(b.dataset.tab).classList.remove('hidden');
});
async function api(path, options){
  const r = await fetch(path, options);
  const data = await r.json().catch(()=>({}));
  if(!r.ok) alert(data.detail || 'خطأ في الطلب');
  return data;
}
async function load(){
  const m = await api('/api/messages');
  $('stats').innerHTML =
    `<div class="stat">رسائل: ${m.stats.total}</div>` +
    `<div class="stat">جديدة: ${m.stats.new}</div>` +
    `<div class="stat">مهام معلّقة: ${m.stats.pending_tasks}</div>` +
    `<div class="stat">مستخدمون: ${m.stats.users}</div>` +
    `<div class="stat">أوامر معلّقة: ${m.stats.pending_commands}</div>`;
  $('inbox').innerHTML = m.items.map(x => {
    const media = x.media_path
      ? (x.media_type === 'photo' ? `<img src="${mediaUrl(x.media_path)}">` : `<a href="${mediaUrl(x.media_path)}">ملف مرفق</a>`)
      : (x.media_type ? `<span class="badge">مرفق بانتظار الحفظ</span>` : '');
    return `<div class="card"><div class="meta"><code>${x.id.slice(0,8)}</code>
      <span class="badge">${x.source==='bot'?'بوت':'حساب شخصي'}</span> ${esc(x.chat_title)} ${esc(x.sender)} — ${x.created_at}</div>
      <div class="text">${esc(x.text)}</div>${media}
      <button class="act" onclick="msgAct('${x.id}','reply')">رد</button>
      <button class="act ok" onclick="msgAct('${x.id}','mark')">معالجة</button>
      <button class="act" onclick="msgAct('${x.id}','save')">حفظ</button>
      <button class="act" onclick="msgAct('${x.id}','forward')">تحويل</button>
      <button class="act danger" onclick="msgAct('${x.id}','delete')">حذف</button></div>`;
  }).join('') || '<div class="card">لا توجد رسائل.</div>';

  const taskStatus = ($('taskStatus')||{}).value || '';
  const tasks = await api('/api/tasks?status=' + encodeURIComponent(taskStatus));
  $('tasksList').innerHTML = tasks.items.map(t => {
    const img = t.image_path ? `<img src="${mediaUrl(t.image_path)}">` : '';
    const note = t.reviewer_note ? `<div class="meta">ملاحظة المراجعة: ${esc(t.reviewer_note)}</div>` : '';
    const review = t.status === 'pending'
      ? `<input id="note-${t.id}" placeholder="ملاحظة (اختياري)">
         <button class="act ok" onclick="review('${t.id}','accepted')">قبول</button>
         <button class="act danger" onclick="review('${t.id}','rejected')">رفض</button>`
      : `<span class="badge">${esc(t.status)}</span>`;
    return `<div class="card"><div class="meta"><code>${t.id.slice(0,8)}</code>
      <span class="badge">${t.kind}</span> مستخدم: ${t.telegram_id||t.user_id} — ${t.created_at}</div>
      <div class="text">${esc(t.description)}</div>${img}${note}${review}</div>`;
  }).join('') || '<div class="card">لا توجد مهام في هذه الحالة.</div>';

  const stock = await api('/api/stock');
  $('stock').innerHTML = `<div class="card"><input type="file" id="stockFile" accept="image/*">
    <input id="stockLabel" placeholder="وصف الصورة (اختياري)">
    <button class="act" onclick="uploadStock()">رفع صورة</button></div>` +
    stock.items.map(s => `<div class="card"><div class="meta"><code>${s.id.slice(0,8)}</code> ${esc(s.label)}</div>
      <img src="/media/stock/${encodeURIComponent(s.file_path.replace(/\\/g,'/').split('/').pop())}">
      <button class="act ${s.active?'warn':'ok'}" onclick="toggleStock('${s.id}',${s.active?0:1})">${s.active?'تعطيل':'تفعيل'}</button></div>`).join('');

  const users = await api('/api/users');
  $('users').innerHTML = users.items.map(u => `<div class="card"><div class="meta">
    <code>${u.telegram_id}</code> @${esc(u.username||'—')} ${u.language} ${esc(u.wallet_type||'—')}
    ${u.banned?'<span class="badge">موقوف</span>':''}</div>
    الرصيد: ${(u.balance_cents/100).toFixed(2)}$ — إحالات: ${u.referral_count} — مكافآت إحالة: ${u.referral_rewards}
    — طلبات سحب: ${u.withdrawal_requests||0} (${((u.withdrawn_cents||0)/100).toFixed(2)}$)
    <button class="act danger" onclick="toggleBan(${u.telegram_id},${u.banned?0:1})">${u.banned?'إلغاء الإيقاف':'إيقاف'}</button></div>`).join('') || '<div class="card">لا يوجد مستخدمون.</div>';

  const wd = await api('/api/withdrawals');
  $('withdrawals').innerHTML = wd.items.map(w => `<div class="card"><div class="meta">
    #${w.id} مستخدم: ${w.user_id} — ${w.created_at} — <span class="badge">${w.status}</span></div>
    المبلغ: ${(w.amount_cents/100).toFixed(2)}$ — ${esc(w.wallet_type)}: ${esc(w.wallet_address)}
    <button class="act ok" onclick="wdStatus(${w.id},'paid')">تم الدفع</button>
    <button class="act danger" onclick="wdStatus(${w.id},'rejected')">رفض وإرجاع الرصيد</button></div>`).join('') || '<div class="card">لا توجد طلبات سحب.</div>';
}
async function msgAct(id, action){
  let payload = {};
  if(action==='reply'){ const t=prompt('اكتب الرد:'); if(!t) return; payload.text=t; }
  await api('/api/action',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({message_id:id,action,payload})}); load();
}
async function review(id, decision){
  const note = ($('note-'+id)||{}).value || '';
  await api('/api/tasks/review',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({task_id:id,decision,note})}); load();
}
async function uploadStock(){
  const f = $('stockFile').files[0];
  if(!f) return alert('اختر صورة أولاً');
  const form = new FormData(); form.append('file', f); form.append('label', $('stockLabel').value||'');
  await api('/api/stock',{method:'POST',body:form}); load();
}
async function toggleStock(id, active){
  await api(`/api/stock/${id}?active=${active}`,{method:'PATCH'}); load();
}
async function toggleBan(id, banned){
  await api(`/api/users/${id}?banned=${banned}`,{method:'PATCH'}); load();
}
async function wdStatus(id, status){
  await api(`/api/withdrawals/${id}?status=${status}`,{method:'PATCH'}); load();
}
load(); setInterval(load, 2000);
</script>
</body>
</html>"""


def _media_url(path: str | None) -> str:
    return str(Path(path).name) if path else ""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return PAGE


@app.get("/api/messages")
def messages() -> dict:
    return {"items": store.list_messages(limit=100), "stats": store.stats()}


@app.post("/api/action")
def action(body: dict) -> dict:
    message_id = str(body.get("message_id", ""))
    name = str(body.get("action", ""))
    if name not in {"reply", "mark", "save", "forward", "delete"}:
        raise HTTPException(status_code=400, detail="إجراء غير معروف")
    message = store.get_message(message_id)
    if not message:
        raise HTTPException(status_code=404, detail="الرسالة غير موجودة")
    payload = body.get("payload") or {}
    if name == "reply" and not str(payload.get("text", "")).strip():
        raise HTTPException(status_code=400, detail="نص الرد مطلوب")
    command_id = store.add_command(message_id, message["source"], name, payload)
    return {"ok": True, "command_id": command_id}


@app.get("/api/tasks")
def tasks(status: str | None = None) -> dict:
    items = store.list_tasks(status=status or None, limit=100)
    for item in items:
        path = item.get("file_path")
        if not path and item.get("stock_id"):
            stock = store.get_stock(item["stock_id"])
            path = stock["file_path"] if stock else None
        if item.get("stock_id") and path:
            item["image_path"] = f"stock/{_media_url(path)}"
        else:
            item["image_path"] = _media_url(path)
    return {"items": items}


@app.post("/api/tasks/review")
def review_task(body: dict) -> dict:
    task_id = str(body.get("task_id", ""))
    decision = str(body.get("decision", ""))
    if decision not in {"accepted", "rejected"}:
        raise HTTPException(status_code=400, detail="قرار غير معروف")
    note = str(body.get("note", "")).strip()
    if not store.get_task(task_id):
        raise HTTPException(status_code=404, detail="المهمة غير موجودة")
    task = store.review_task(task_id, decision, note)
    if not task:
        raise HTTPException(status_code=409, detail="تمت مراجعة هذه المهمة مسبقاً")
    from bot_adapter import T

    user = store.get_user(task["user_id"])
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    language = user["language"] if user["language"] in T else "ar"
    if decision == "rejected" and note:
        text = T[language]["rejected_reason"].format(reason=note)
    else:
        text_key = "accepted" if decision == "accepted" else "rejected"
        text = T[language][text_key].format(amount=f"{task['reward_cents'] / 100:.2f}")
    store.add_command(
        None,
        "bot",
        "notify",
        {"user_id": task["user_id"], "text": text},
    )
    return {"ok": True, "status": decision}


@app.get("/api/stock")
def stock_list() -> dict:
    return {"items": store.list_stock(active_only=False)}


@app.post("/api/stock")
async def stock_upload(file: UploadFile = File(...), label: str = "") -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="ملف غير صالح")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        raise HTTPException(status_code=400, detail="الرجاء رفع صورة")
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="حجم الصورة أكبر من 10 ميغابايت")
    import uuid

    name = f"{uuid.uuid4().hex}{suffix}"
    target = store.STOCK_DIR / name
    target.write_bytes(content)
    stock_id = store.add_stock(str(target), label)
    return {"ok": True, "id": stock_id}


@app.patch("/api/stock/{stock_id}")
def stock_toggle(stock_id: str, active: int = 1) -> dict:
    with store.connect() as connection:
        cursor = connection.execute(
            "UPDATE stock_images SET active = ? WHERE id = ?", (int(bool(active)), stock_id)
        )
    if not cursor.rowcount:
        raise HTTPException(status_code=404, detail="الصورة غير موجودة")
    return {"ok": True}


@app.get("/api/users")
def users() -> dict:
    totals = store.withdrawal_totals_by_user()
    items = store.list_users(limit=200)
    for item in items:
        summary = totals.get(item["telegram_id"], {})
        item["withdrawal_requests"] = summary.get("requests", 0)
        item["withdrawn_cents"] = summary.get("total_cents", 0)
    return {"items": items}


@app.patch("/api/users/{telegram_id}")
def user_toggle(telegram_id: int, banned: int = 1) -> dict:
    with store.connect() as connection:
        cursor = connection.execute(
            "UPDATE users SET banned = ? WHERE telegram_id = ?", (int(bool(banned)), telegram_id)
        )
    if not cursor.rowcount:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    return {"ok": True}


@app.get("/api/withdrawals")
def withdrawals() -> dict:
    return {"items": store.list_withdrawals(limit=200)}


@app.patch("/api/withdrawals/{withdrawal_id}")
def withdrawal_status(withdrawal_id: int, status: str = "paid") -> dict:
    if status not in {"paid", "rejected"}:
        raise HTTPException(status_code=400, detail="حالة غير معروفة")
    result = store.set_withdrawal_status(withdrawal_id, status)
    if not result:
        raise HTTPException(status_code=404, detail="طلب السحب غير موجود")
    return {"ok": True}


app.mount("/media", StaticFiles(directory=str(store.MEDIA_DIR)), name="media")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=DASHBOARD_PORT)


if __name__ == "__main__":
    main()
