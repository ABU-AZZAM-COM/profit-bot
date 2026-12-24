"""لوحة تحكم محلية احترافية: مراجعة المهام، المخزون، المستخدمون، السحوبات، الأكواد، الأنواع."""

import asyncio
import csv
import hmac
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile, Depends, Request
from fastapi.responses import HTMLResponse, StreamingResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import db_persistence
import store
from config import (
    ADMIN_TOKEN,
    DAILY_MIN_IMAGES,
    DAILY_PENALTY_PERCENT,
    DASHBOARD_PORT,
    PANEL_SLUG,
    POINTS_PER_DOLLAR,
    WRONG_CATEGORY_PENALTY_CENTS,
)

app = FastAPI(
    title="لوحة تحكم البوت",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


async def verify_admin(request: Request):
    """التحقق من كلمة المرور عبر كوكي HttpOnly أو الرأس (لا كلمة مرور في الرابط)."""
    if not ADMIN_TOKEN:
        # إذا لم يتم ضبط توكن، اللوحة تعمل محلياً فقط ولا تسمح بالوصول الخارجي
        if request.client and request.client.host not in (
            "127.0.0.1",
            "localhost",
            "testclient",
        ):
            raise HTTPException(status_code=403, detail="Admin token not configured on server")
        return

    token = request.headers.get("X-Admin-Token") or request.cookies.get("admin_token")
    # توافق مع الروابط القديمة التي كانت تمرّر التوكن في الاستعلام
    if not token:
        token = request.query_params.get("token") or ""
    if not hmac.compare_digest(str(token), ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="كلمة المرور غير صحيحة")


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    # قائمة المسارات التي لا تتطلب مصادقة
    public_paths = ("/login", "/logout", "/ping", "/health", "/manifest.webmanifest", "/sw.js")
    if any(request.url.path == p or request.url.path.startswith(p + "/") for p in public_paths):
        return await call_next(request)

    try:
        await verify_admin(request)
    except HTTPException as e:
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": e.detail}, status_code=e.status_code)
        target = f"/login?next={request.url.path}" if request.url.path != "/" else "/login"
        return RedirectResponse(url=target)

    return await call_next(request)


LOGIN_PAGE = r"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0b1120">
<title>دخول لوحة الإدارة — بوت الربح</title>
<link rel="manifest" href="/manifest.webmanifest">
<style>
  :root{--bg:#0b1120;--card:#131c31;--line:#263450;--text:#e8eefb;--muted:#8fa1c0;--brand:#3b82f6;--ok:#22c55e}
  *{box-sizing:border-box}
  body{min-height:100vh;margin:0;display:grid;place-items:center;padding:20px;color:var(--text);
    font-family:"Segoe UI",Tahoma,"Noto Kufi Arabic",Arial,sans-serif;
    background:radial-gradient(900px 500px at 80% -10%,#1b2d50 0%,var(--bg) 60%)}
  .card{width:min(100%,390px);background:var(--card);border:1px solid var(--line);border-radius:20px;
    padding:30px 26px;box-shadow:0 24px 60px rgba(0,0,0,.35)}
  .logo{width:56px;height:56px;border-radius:16px;display:grid;place-items:center;font-size:28px;
    background:linear-gradient(135deg,#3b82f6,#1d4ed8);margin-bottom:16px}
  h1{font-size:21px;margin:0 0 6px}
  p{color:var(--muted);margin:0 0 22px;font-size:13px}
  label{display:block;font-size:13px;margin-bottom:8px;color:var(--muted)}
  .field{position:relative}
  input{width:100%;padding:13px 44px 13px 13px;margin-bottom:14px;background:#0e1629;
    border:1px solid var(--line);color:#fff;border-radius:11px;font-size:16px;outline:none}
  input:focus{border-color:var(--brand);box-shadow:0 0 0 3px rgba(59,130,246,.18)}
  .eye{position:absolute;left:12px;top:12px;background:none;border:0;color:var(--muted);cursor:pointer;font-size:18px}
  button{width:100%;padding:13px;background:linear-gradient(135deg,#3b82f6,#1d4ed8);border:0;
    color:#fff;border-radius:11px;font-size:15px;font-weight:700;cursor:pointer}
  button:active{transform:scale(.99)}
  .msg{margin-top:14px;font-size:13px;min-height:20px;text-align:center;color:var(--ok)}
  .msg.err{color:#f87171}
  .hint{margin-top:18px;font-size:11px;color:var(--muted);text-align:center;line-height:1.7}
</style>
</head>
<body>
<div class="card">
  <div class="logo">💼</div>
  <h1>لوحة قيادة بوت الربح</h1>
  <p>أدخل كلمة المرور للوصول من الهاتف أو الحاسوب</p>
  <form id="form" autocomplete="on">
    <label for="pass">كلمة المرور</label>
    <div class="field">
      <input id="pass" name="token" type="password" placeholder="••••••••••••" required autofocus>
      <button type="button" class="eye" id="eye" aria-label="إظهار كلمة المرور">👁️</button>
    </div>
    <button type="submit" id="submit">دخول آمن</button>
    <div class="msg" id="msg"></div>
  </form>
  <div class="hint">الجلسة محفوظة في كوكي HttpOnly ولا تُرسل كلمة المرور داخل الرابط.<br>يمكنك إضافة اللوحة إلى الشاشة الرئيسية للوصول السريع.</div>
</div>
<script>
const form=document.getElementById('form'), msg=document.getElementById('msg');
const pass=document.getElementById('pass'), eye=document.getElementById('eye');
eye.onclick=()=>{pass.type=pass.type==='password'?'text':'password';};
form.onsubmit=async e=>{
  e.preventDefault();
  msg.className='msg'; msg.textContent='جارٍ التحقق...';
  try{
    const r=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({token:pass.value})});
    const d=await r.json().catch(()=>({}));
    if(!r.ok){msg.className='msg err';msg.textContent=d.detail||'كلمة المرور غير صحيحة';return;}
    const next=new URLSearchParams(location.search).get('next')||location.pathname.replace(/^\/login\/?$/,'/');
    location.replace(next.startsWith('/')&&!next.startsWith('//')?next:'/');
  }catch(err){msg.className='msg err';msg.textContent='تعذّر الاتصال، حاول مرة أخرى';}
};
if('serviceWorker' in navigator){navigator.serviceWorker.register('/sw.js').catch(()=>{});}
</script>
</body>
</html>
"""


@app.get("/login", response_class=HTMLResponse)
def login_page(token: str | None = None):
    # توافق مع الروابط القديمة: إن وُجدت كلمة صحيحة ننشئ الجلسة ونحوّل دون إبقائها في الرابط
    if token and ADMIN_TOKEN and hmac.compare_digest(token, ADMIN_TOKEN):
        resp = RedirectResponse(url="/", status_code=303)
        resp.set_cookie("admin_token", token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30)
        return resp
    return HTMLResponse(LOGIN_PAGE)


@app.post("/login")
async def login_submit(request: Request):
    raw = ""
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            body = await request.json()
            raw = str(body.get("token", ""))
        except Exception:
            raw = ""
    else:
        form = await request.form()
        raw = str(form.get("token", ""))
    if not ADMIN_TOKEN or not hmac.compare_digest(raw, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="كلمة المرور غير صحيحة")
    next_path = request.query_params.get("next") or "/"
    if not next_path.startswith("/") or next_path.startswith("//"):
        next_path = "/"
    resp = JSONResponse({"ok": True, "next": next_path})
    resp.set_cookie(
        "admin_token",
        raw,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=60 * 60 * 24 * 30,
    )
    return resp


@app.post("/logout")
def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("admin_token")
    return resp


@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(
        {
            "name": "لوحة قيادة بوت الربح",
            "short_name": "بوت الربح",
            "start_url": f"/{PANEL_SLUG}",
            "display": "standalone",
            "background_color": "#0b1120",
            "theme_color": "#0b1120",
            "dir": "rtl",
            "lang": "ar",
            "icons": [],
        }
    )


@app.get("/sw.js", response_class=HTMLResponse)
def service_worker():
    return HTMLResponse(
        "self.addEventListener('install',e=>self.skipWaiting());"
        "self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));",
        media_type="application/javascript",
    )

PAGE = r"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0b1120">
<link rel="manifest" href="/manifest.webmanifest">
<title>لوحة تحكم بوت الربح</title>
<style>
  :root{
    --bg:#0b1120; --panel:#131c31; --panel2:#1a2540; --line:#263450;
    --text:#e8eefb; --muted:#8fa1c0; --brand:#3b82f6; --brand2:#1d4ed8;
    --ok:#22c55e; --warn:#f59e0b; --danger:#ef4444; --radius:14px;
  }
  *{box-sizing:border-box}
  body{margin:0;background:radial-gradient(1200px 600px at 80% -10%,#16233f 0%,var(--bg) 55%);
    color:var(--text);font-family:"Segoe UI",Tahoma,"Noto Kufi Arabic",Arial,sans-serif;font-size:14px;line-height:1.6}
  header{position:sticky;top:0;z-index:20;display:flex;align-items:center;gap:14px;flex-wrap:wrap;
    padding:14px 22px;background:rgba(11,17,32,.86);backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
  .brand{font-size:19px;font-weight:700;display:flex;align-items:center;gap:9px}
  .brand span.logo{width:34px;height:34px;display:grid;place-items:center;border-radius:10px;
    background:linear-gradient(135deg,var(--brand),#7c3aed);font-size:18px}
  .live{margin-inline-start:auto;display:flex;align-items:center;gap:8px;color:var(--muted);font-size:12.5px}
  .dot{width:8px;height:8px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 4px rgba(34,197,94,.16)}
  main{padding:20px 22px 60px;max-width:1400px;margin:0 auto}
  .stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:12px;margin-bottom:18px}
  .stat{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);
    border-radius:var(--radius);padding:13px 15px}
  .stat .k{color:var(--muted);font-size:12px;display:flex;gap:6px;align-items:center}
  .stat .v{font-size:21px;font-weight:700;margin-top:2px;white-space:nowrap}
  .stat .v small{font-size:12px;color:var(--muted);font-weight:500}
  .stat.ok .v{color:var(--ok)} .stat.warn .v{color:var(--warn)} .stat.brand .v{color:#93c5fd}
  .tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:16px}
  .tabs button{background:var(--panel);color:var(--muted);border:1px solid var(--line);padding:9px 15px;
    border-radius:999px;cursor:pointer;font:inherit;transition:.15s}
  .tabs button:hover{color:var(--text);border-color:#3b4c72}
  .tabs button.active{background:var(--brand);border-color:var(--brand);color:#fff;font-weight:600}
  .toolbar{display:flex;gap:9px;flex-wrap:wrap;align-items:flex-end;margin-bottom:14px}
  .field{display:flex;flex-direction:column;gap:5px;font-size:12px;color:var(--muted)}
  .field input,.field select{min-width:150px}
  .form-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:8px;margin-top:10px}
  .form-grid input{width:100%}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:15px;margin-bottom:12px}
  .card.flex{display:flex;gap:16px;align-items:flex-start}
  .card.flex img{margin:0}
  .meta{color:var(--muted);font-size:12.5px;margin-bottom:8px;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
  .badge{background:var(--panel2);border:1px solid var(--line);padding:2px 9px;border-radius:999px;font-size:11.5px}
  .badge.ok{color:#86efac;border-color:#14532d;background:#0f2a1a}
  .badge.warn{color:#fcd34d;border-color:#78350f;background:#2a1f0c}
  .badge.danger{color:#fca5a5;border-color:#7f1d1d;background:#2a1414}
  .badge.info{color:#93c5fd;border-color:#1e3a8a;background:#111f3d}
  .desc{white-space:pre-wrap;margin:4px 0 10px;font-size:14.5px}
  img{max-width:280px;max-height:210px;border-radius:10px;display:block;border:1px solid var(--line)}
  button.act{background:var(--brand);color:#fff;border:0;border-radius:9px;padding:8px 14px;cursor:pointer;
    font:inherit;font-weight:600;transition:.15s}
  button.act:hover{filter:brightness(1.1)}
  button.act:disabled{opacity:.45;cursor:not-allowed}
  button.ok{background:var(--ok)} button.danger{background:var(--danger)} button.warn{background:var(--warn)}
  button.ghost{background:transparent;color:var(--muted);border:1px solid var(--line);font-weight:500}
  input,select,textarea{background:#0d1526;color:var(--text);border:1px solid var(--line);
    padding:8px 11px;border-radius:9px;font:inherit;outline:none}
  input:focus,select:focus,textarea:focus{border-color:var(--brand);box-shadow:0 0 0 3px rgba(59,130,246,.16)}
  code{background:#0d1526;border:1px solid var(--line);padding:1px 7px;border-radius:6px;font-size:12.5px}
  .hidden{display:none}
  .empty{color:var(--muted);text-align:center;padding:26px;border:1px dashed var(--line);border-radius:var(--radius)}
  #toast{position:fixed;inset-block-end:22px;inset-inline-start:22px;z-index:50;display:flex;flex-direction:column;gap:8px}
  .toast{background:var(--panel2);border:1px solid var(--line);border-inline-start:4px solid var(--brand);
    padding:11px 15px;border-radius:10px;box-shadow:0 14px 34px rgba(0,0,0,.45);animation:slide .2s ease}
  .toast.ok{border-inline-start-color:var(--ok)} .toast.err{border-inline-start-color:var(--danger)}
  @keyframes slide{from{transform:translateY(8px);opacity:0}}
  .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(400px,1fr));gap:12px}
  .decide{display:grid;gap:8px;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line)}
  .decide .line1,.decide .line2{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .decide input[type=number]{width:86px}
  .muted{color:var(--muted)}
  .row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
  .backup-box{display:grid;gap:8px}
  .backup-box .kv{display:flex;justify-content:space-between;gap:10px;border-bottom:1px dashed var(--line);padding:5px 0;font-size:13px}
  .backup-box .kv b{font-weight:600}
  textarea{resize:vertical}
  @media (max-width:760px){
    header{padding:11px 13px;gap:8px}
    .brand{font-size:16px}
    .brand span.logo{width:30px;height:30px;font-size:16px}
    .live{font-size:11.5px;gap:6px;flex-wrap:wrap;margin-inline-start:0}
    main{padding:12px 12px 46px}
    .stats{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}
    .stat{padding:11px 12px}
    .stat .v{font-size:18px}
    .tabs{flex-wrap:nowrap;overflow-x:auto;padding-bottom:6px;margin-inline:-4px;scrollbar-width:thin}
    .tabs button{flex:0 0 auto;padding:8px 13px;font-size:13px}
    .grid{grid-template-columns:1fr}
    .card{padding:12px;border-radius:12px}
    .card.flex{flex-direction:column;gap:10px}
    img{max-width:100%;height:auto}
    .toolbar{gap:7px}
    .field{flex:1 1 140px}
    .field input,.field select{min-width:0;width:100%}
    button.act,.tabs button{min-height:38px}
    table{font-size:12px}
    .toast{font-size:12.5px}
  }
</style>
</head>
<body>
<header>
  <div class="brand"><span class="logo">🤖</span> لوحة تحكم بوت الربح</div>
  <div class="live"><span class="dot"></span> مباشر · آخر تحديث <span id="updated">--:--:--</span>
    <button class="act ghost" onclick="load()">تحديث</button>
    <button class="act ghost" onclick="doLogout()">خروج</button></div>
</header>
<main>
  <section class="stats" id="stats"></section>
  <nav class="tabs" id="tabs">
    <button data-tab="tasks" class="active">المهام</button>
    <button data-tab="inbox">الوارد</button>
    <button data-tab="stock">مخزون الصور</button>
    <button data-tab="withdrawals">السحوبات</button>
    <button data-tab="users">المستخدمون</button>
    <button data-tab="codes">أكواد الدخول</button>
    <button data-tab="categories">أنواع الصور</button>
    <button data-tab="audit">سجل العمليات</button>
    <button data-tab="commandCenter">مركز القيادة</button>
  </nav>

  <div id="tasks" class="tab"></div>
  <div id="inbox" class="tab hidden"></div>
  <div id="stock" class="tab hidden"></div>
  <div id="withdrawals" class="tab hidden"></div>
  <div id="users" class="tab hidden"></div>
  <div id="codes" class="tab hidden"></div>
  <div id="categories" class="tab hidden"></div>
  <div id="audit" class="tab hidden"></div>
  <div id="commandCenter" class="tab hidden"></div>
</main>
<div id="toast"></div>

<script>
const $ = id => document.getElementById(id);
const state = {tab:'tasks', status:'pending', category:'', query:'', selected:new Set()};
let WRONG_CATEGORY_REASON = 'ليست ضمن القسم المخصص';
let WRONG_CATEGORY_PENALTY = 2000;
let POINTS_PER_DOLLAR = 45;

/* لا نعيد بناء القائمة إلا إذا تغيّرت البيانات — حتى لا تُبطل الأزرار
   أثناء تحضير النقر (المتصفح يستبدل عناصر DOM عند إعادة الرسم). */
const lastRender = {};
function changed(key, signature){
  if(lastRender[key] === signature) return false;
  lastRender[key] = signature;
  return true;
}

function esc(s){ return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
function mediaUrl(path){
  if(!path) return '';
  const rel = String(path).replace(/\\/g,'/');
  const parts = rel.split('/').filter(Boolean);
  const name = parts.pop();
  // المسار المطلق: نأخذ اسم الملف فقط (وإلا تسرّب المسار الكامل في الرابط).
  const absolute = /^[a-zA-Z]:/.test(parts[0]||'') || rel.startsWith('/');
  const folder = (!absolute && parts.length) ? parts.join('/')+'/' : '';
  return '/media/'+folder+encodeURIComponent(name);
}
function toast(message, kind){
  const box = $('toast');
  const item = document.createElement('div');
  item.className = 'toast '+(kind||'');
  item.textContent = message;
  box.appendChild(item);
  setTimeout(()=>item.remove(), 4200);
}
async function api(path, options){
  const r = await fetch(path, options);
  const data = await r.json().catch(()=>({}));
  if(!r.ok){ toast(data.detail || 'خطأ في الطلب', 'err'); throw new Error(data.detail||'error'); }
  return data;
}
function statusBadge(status){
  const map = {pending:['قيد المراجعة',''], accepted:['مقبولة','ok'], rejected:['مرفوضة','danger'],
               requested:['مطلوب','info'], paid:['مدفوع','ok']};
  const item = map[status] || [status,''];
  return `<span class="badge ${item[1]}">${esc(item[0])}</span>`;
}
function points(points){ return `${points||0} نقطة`; }

/* لا نعيد الرسم أثناء الكتابة حتى لا تُقطع نصوص الملاحظات */
function isTyping(){
  const el = document.activeElement;
  return el && (el.tagName==='INPUT' || el.tagName==='TEXTAREA');
}

async function load(){
  const stats = await api('/api/stats');
  WRONG_CATEGORY_PENALTY = stats.wrong_category_penalty_cents || 0;
  POINTS_PER_DOLLAR = stats.points_per_dollar || 45;
  $('stats').innerHTML = [
    ['brand','⏳','مهام قيد المراجعة', stats.pending_tasks, ''],
    ['warn','🔸','نقاط قيد المراجعة', stats.pending_points, 'نقطة'],
    ['ok','✅','مقبولة', stats.accepted_today, ''],
    ['','💰','نقاط مقبولة', stats.paid_points, 'نقطة'],
    ['','👥','المستخدمون', stats.users, ''],
    ['','🏦','سحوبات معلّقة', stats.pending_withdrawals, ''],
  ].map(s=>`<div class="stat ${s[0]}"><div class="k"><span>${s[1]}</span><span>${s[2]}</span></div><div class="v">${s[3]} <small>${s[4]||''}</small></div></div>`).join('');

  const typing = isTyping();
  if(!typing) await renderTab();
  $('updated').textContent = new Date().toLocaleTimeString('ar-EG',{hour12:false});
}

async function renderTab(){
  if(state.tab==='tasks') return renderTasks();
  if(state.tab==='inbox') return renderInbox();
  if(state.tab==='stock') return renderStock();
  if(state.tab==='withdrawals') return renderWithdrawals();
  if(state.tab==='users') return renderUsers();
  if(state.tab==='codes') return renderCodes();
  if(state.tab==='categories') return renderCategories();
  if(state.tab==='audit') return renderAudit();
  if(state.tab==='commandCenter') return renderCommandCenter();
}

/* ------------------------------------------------------------ المهام */
async function renderTasks(){
  const cats = (await api('/api/categories')).items;
  const options = cats.map(c=>`<option value="${esc(c.key)}">${esc(c.label_ar)}</option>`).join('');
  const query = state.query ? `&query=${encodeURIComponent(state.query)}` : '';
  const data = await api(`/api/tasks?status=${encodeURIComponent(state.status)}&category=${encodeURIComponent(state.category)}${query}`);
  const signature = JSON.stringify([
    state.status, state.category, state.query, [...state.selected].sort(),
    ...data.items.map(t=>[t.id,t.status,t.points,t.reviewer_note,t.quality_score,t.description]),
  ]);
  if(!changed('tasks', signature)) return;
  const reasons = [
    {label:'جودة منخفضة', penalty:false},
    {label:'ليست ضمن القسم المخصص', penalty:true},
    {label:'مكررة', penalty:false},
    {label:'بدون وصف', penalty:false},
    {label:'غير واضحة', penalty:false},
    {label:'محتوى غير مناسب', penalty:false},
  ];
  $('tasks').innerHTML = `
    <div class="toolbar">
      <label class="field"><span>الحالة</span>
        <select id="taskStatus" onchange="state.status=this.value;load()">
          <option value="pending" ${state.status==='pending'?'selected':''}>قيد المراجعة</option>
          <option value="accepted" ${state.status==='accepted'?'selected':''}>مقبولة</option>
          <option value="rejected" ${state.status==='rejected'?'selected':''}>مرفوضة</option>
          <option value="" ${state.status===''?'selected':''}>الكل</option>
        </select>
      </label>
      <label class="field"><span>النوع</span>
        <select id="taskCategory" onchange="state.category=this.value;load()">
          <option value="">كل الأنواع</option>${options}
        </select>
      </label>
      <label class="field"><span>بحث</span>
        <input id="taskQuery" placeholder="معرّف المهمة أو المستخدم أو نص الوصف" value="${esc(state.query)}"
               oninput="state.query=this.value" onkeyup="if(event.key==='Enter')load()">
      </label>
      <button class="act ghost" onclick="load()">بحث</button>
      <button class="act ok" onclick="bulkReview('accepted')">قبول المحدد</button>
      <button class="act danger" onclick="bulkReview('rejected')">رفض المحدد</button>
      <span class="muted" id="selCount">${state.selected.size} محدد</span>
    </div>` +
    (data.items.length ? `<div class="grid">` + data.items.map(t=>`
      <div class="card">
        ${t.status==='pending' ? `<label class="badge" title="تحديد للمراجعة الجماعية">
          <input type="checkbox" ${state.selected.has(t.id)?'checked':''}
                 onchange="toggleSelect('${t.id}',this.checked)"> تحديد</label>` : ''}
        ${t.image_path ? `<img src="${mediaUrl(t.image_path)}" loading="lazy">` : ''}
        <div class="meta">
          <code>${esc(t.id.slice(0,8))}</code>
          ${t.category ? `<span class="badge info">${esc(t.category)}</span>` : ''}
          <span class="badge">${points(t.points)}</span>
          ${t.quality_score ? `<span class="badge ${t.quality_score>=75?'ok':'warn'}">الجودة ${t.quality_score}/100</span>` : ''}
          ${statusBadge(t.status)}
        </div>
        <div class="desc">${esc(t.description || '(بلا وصف)')}</div>
        ${t.quality_note ? `<div class="meta">ملاحظات الفحص الآلي: ${esc(t.quality_note)}</div>` : ''}
        <div class="meta">مستخدم: ${esc(t.telegram_id||t.user_id)} — ${esc(t.created_at)}</div>
        ${t.status==='pending' ? `
        <div class="decide">
          <div class="line1">
            <button class="act ok" onclick="review('${t.id}','accepted')">قبول</button>
            <input id="points-${t.id}" type="number" min="0" value="${t.points||0}" title="النقاط الممنوحة عند القبول">
            <span class="muted">نقطة تُمنح</span>
            <button class="act danger" onclick="review('${t.id}','rejected')">رفض</button>
            <input id="penalty-${t.id}" type="number" min="0" value="0" title="النقاط المخصومة عند الرفض">
            <span class="muted">نقطة تُخصم</span>
          </div>
          <div class="line2">
            <select id="reason-${t.id}" onchange="document.getElementById('note-${t.id}').value=this.value">
              <option value="">سبب الرفض…</option>${reasons.map(r=>`<option>${esc(r.label)}</option>`).join('')}
            </select>
            <input id="note-${t.id}" placeholder="ملاحظة للمستخدم" style="flex:1;min-width:160px">
          </div>
        </div>` : `<div class="meta">${t.reviewer_note ? 'ملاحظة المراجعة: '+esc(t.reviewer_note) : ''}</div>`}
      </div>`).join('') + `</div>` : `<div class="empty">لا توجد مهام في هذه الحالة.</div>`);
}

function toggleSelect(id, checked){
  if(checked) state.selected.add(id); else state.selected.delete(id);
  const counter = $('selCount');
  if(counter) counter.textContent = state.selected.size+' محدد';
}
async function bulkReview(decision){
  if(!state.selected.size) return toast('اختر مهاماً أولاً','err');
  const ids = [...state.selected];
  const label = decision==='accepted' ? 'قبول' : 'رفض';
  if(!confirm(`سيتم ${label} ${ids.length} مهمة وإشعار أصحابها. متابعة؟`)) return;
  try{
    const res = await api('/api/tasks/bulk-review',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({task_ids:ids, decision, note:''})});
    toast(`تم ${label} ${res.done} مهمة${res.failed?` — فشل ${res.failed}`:''}`, res.failed?'err':'ok');
    state.selected.clear();
    load();
  }catch(e){}
}
async function review(id, decision){
  const note = (document.getElementById('note-'+id) || {}).value || '';
  const pointsField = document.getElementById('points-'+id);
  const points = pointsField ? parseInt(pointsField.value || '0', 10) : undefined;
  const penaltyField = document.getElementById('penalty-'+id);
  const penaltyPoints = penaltyField ? parseInt(penaltyField.value || '0', 10) : 0;
  const body = {task_id:id, decision, note};
  if(decision==='accepted' && !Number.isNaN(points)) body.points = points;
  if(decision==='rejected' && !Number.isNaN(penaltyPoints) && penaltyPoints > 0){
    body.penalty_points = penaltyPoints;
  }
  if(!confirm(decision==='accepted' ? 'قبول المهمة وإشعار المستخدم؟' : 'رفض المهمة وإشعار المستخدم؟')) return;
  try{
    const res = await api('/api/tasks/review',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(body)});
    let message = decision==='accepted' ? `تم القبول — ${res.points||0} نقطة (${res.amount||0}$)` : 'تم الرفض وإشعار المستخدم';
    if(res.penalty_cents) message += ` — خُصم ${(res.penalty_cents/100).toFixed(2)}$`;
    if(res.daily_penalty_points) message += ` — خُصم ${res.daily_penalty_points} نقطة (أقل من 3 صور اليوم)`;
    toast(message, 'ok');
    load();
  }catch(e){}
}

/* ------------------------------------------------------------ الوارد */
async function renderInbox(){
  const data = await api('/api/messages');
  const tasks = (await api('/api/tasks?status=')).items;
  const cats = (await api('/api/categories')).items;
  const names = {}; const icons = {};
  cats.forEach(c=>{ names[c.key]=c.label_ar; icons[c.key]=c.icon; });

  /* الصور مصنّفة حسب النوع الذي أُرسلت منه */
  const groups = {};
  tasks.forEach(t=>{
    const key = t.category || 'other';
    (groups[key] = groups[key] || []).push(t);
  });
  const keys = Object.keys(groups).sort((a,b)=> a==='other'?1 : b==='other'?-1 : names[a].localeCompare(names[b],'ar'));
  const signature = JSON.stringify([keys, tasks.map(t=>[t.id,t.status,t.description]), data.items.map(m=>m.id)]);
  if(!changed('inbox', signature)) return;

  const blocks = keys.map(key=>{
    const title = key==='other' ? 'أخرى' : `${icons[key]||''} ${names[key]||key}`;
    const items = groups[key].map(t=>`
      <div class="card flex">
        ${t.image_path ? `<img src="${mediaUrl(t.image_path)}" loading="lazy">` : ''}
        <div style="flex:1">
          <div class="meta"><code>${esc(t.id.slice(0,8))}</code> ${statusBadge(t.status)}
            ${t.points?`<span class="badge">${t.points} نقطة</span>`:''}
            — مستخدم: ${esc(t.telegram_id||t.user_id)}</div>
          <div class="desc">${esc(t.description||'(بلا وصف)')}</div>
          <div class="row">
            ${t.image_path?`<a class="act" href="${mediaUrl(t.image_path)}" download>تنزيل</a>`:''}
            <button class="act danger" onclick="deleteTask('${t.id}')">حذف من اللوحة</button>
          </div>
        </div>
      </div>`).join('');
    return `<div><div class="meta" style="font-size:14px;color:var(--text);font-weight:700;margin:14px 0 8px">${esc(title)} · ${groups[key].length}</div>${items}</div>`;
  }).join('');

  const messages = data.items.map(x=>{
    const media = x.media_path
      ? (x.media_type==='photo' ? `<img src="${mediaUrl(x.media_path)}">` : `<a href="${mediaUrl(x.media_path)}">ملف مرفق</a>`)
      : (x.media_type ? `<span class="badge">مرفق بانتظار الحفظ</span>` : '');
    return `<div class="card">
      <div class="meta"><code>${esc(x.id.slice(0,8))}</code>
        <span class="badge">${x.source==='bot'?'بوت':'حساب شخصي'}</span>
        ${esc(x.chat_title)} ${esc(x.sender)} — ${esc(x.created_at)}</div>
      <div class="desc">${esc(x.text)}</div>${media}
      <div class="row">
        <button class="act" onclick="msgAct('${x.id}','reply')">رد</button>
        <button class="act ok" onclick="msgAct('${x.id}','mark')">معالجة</button>
        <button class="act" onclick="msgAct('${x.id}','save')">حفظ</button>
        <button class="act" onclick="msgAct('${x.id}','forward')">تحويل</button>
        <button class="act danger" onclick="msgAct('${x.id}','delete')">حذف</button>
      </div></div>`;
  }).join('');

  $('inbox').innerHTML = `<div class="meta" style="font-size:14px;color:var(--text);font-weight:700;margin:4px 0 8px">الصور حسب النوع</div>`
    + (blocks || '<div class="empty">لا توجد صور بعد.</div>')
    + `<div class="meta" style="font-size:14px;color:var(--text);font-weight:700;margin:18px 0 8px">الرسائل</div>`
    + (messages || '<div class="card">صندوق الوارد فارغ.</div>');
}
async function deleteTask(id){
  if(!confirm('حذف المهمة من اللوحة؟ (لا يُحذف شيء من تليجرام)')) return;
  try{ await api(`/api/tasks/${id}`,{method:'DELETE'}); toast('حُذفت المهمة من اللوحة','ok'); load(); }catch(e){}
}
async function msgAct(id, action){
  let payload = {};
  if(action==='reply'){ const t = prompt('اكتب الرد:'); if(!t) return; payload.text=t; }
  try{ await api('/api/action',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({message_id:id,action,payload})}); toast('تم تنفيذ الأمر','ok'); load(); }catch(e){}
}

/* ------------------------------------------------------------ المخزون */
async function renderStock(){
  const stock = await api('/api/stock');
  $('stock').innerHTML = `<div class="card">
      <div class="row">
        <input type="file" id="stockFile" accept="image/*">
        <input id="stockLabel" placeholder="وصف الصورة (اختياري)">
        <button class="act" onclick="uploadStock()">رفع صورة</button>
      </div></div>` +
    (stock.items.length ? stock.items.map(s=>`<div class="card flex">
        <img src="/media/stock/${encodeURIComponent(s.file_path.replace(/\\/g,'/').split('/').pop())}">
        <div>
          <div class="meta"><code>${esc(s.id.slice(0,8))}</code> ${esc(s.label||'')} ${s.active?'':'<span class="badge danger">معطّلة</span>'}</div>
          <div class="row">
            <button class="act ${s.active?'warn':'ok'}" onclick="toggleStock('${s.id}',${s.active?0:1})">${s.active?'تعطيل':'تفعيل'}</button>
            <button class="act danger" onclick="deleteStock('${s.id}')">حذف</button>
          </div>
        </div></div>`).join('') : `<div class="empty">لا يوجد مخزون — ارفع صورة لبدء مهمة «وصف صورة».</div>`);
}
async function uploadStock(){
  const f = $('stockFile').files[0];
  if(!f) return toast('اختر صورة أولاً','err');
  const form = new FormData(); form.append('file', f); form.append('label', $('stockLabel').value||'');
  try{ await api('/api/stock',{method:'POST',body:form}); toast('تم رفع الصورة','ok'); load(); }catch(e){}
}
async function toggleStock(id, active){
  try{ await api(`/api/stock/${id}?active=${active}`,{method:'PATCH'}); load(); }catch(e){}
}
async function deleteStock(id){
  if(!confirm('حذف الصورة من المخزون؟')) return;
  try{ await api(`/api/stock/${id}`,{method:'DELETE'}); toast('تم الحذف','ok'); load(); }catch(e){}
}

/* ------------------------------------------------------------ السحوبات */
async function renderWithdrawals(){
  const wd = await api('/api/withdrawals');
  $('withdrawals').innerHTML = wd.items.length ? wd.items.map(w=>`<div class="card">
    <div class="meta">#${w.id} — مستخدم: ${w.user_id} — ${esc(w.created_at)} — ${statusBadge(w.status)}</div>
    <div class="desc">المبلغ: ${(w.amount_cents/100).toFixed(2)}$ — ${esc(w.wallet_type)}: ${esc(w.wallet_address)}</div>
    <div class="row">
      <button class="act ok" onclick="wdStatus(${w.id},'paid')">تم الدفع</button>
      <button class="act danger" onclick="wdStatus(${w.id},'rejected')">رفض وإرجاع الرصيد</button>
    </div></div>`).join('') : `<div class="empty">لا توجد طلبات سحب.</div>`;
}
async function wdStatus(id, status){
  if(!confirm(status==='paid' ? 'تأكيد دفع طلب السحب؟' : 'رفض الطلب وإرجاع المبلغ لرصيد المستخدم؟')) return;
  try{ await api(`/api/withdrawals/${id}?status=${status}`,{method:'PATCH'}); toast('تم التحديث','ok'); load(); }catch(e){}
}

/* ------------------------------------------------------------ المستخدمون */
async function renderUsers(){
  const users = await api('/api/users');
  const signature = JSON.stringify(users.items.map(u=>[u.telegram_id,u.balance_cents,u.banned,u.referral_count]));
  if(!changed('users', signature)) return;
  $('users').innerHTML = users.items.length ? `<div class="grid">` + users.items.map(u=>`
    <div class="card">
      <div class="meta"><code>${u.telegram_id}</code> @${esc(u.username||'—')} ${esc(u.language)}
        ${u.gender?`<span class="badge">${u.gender==='female'?'أنثى':'ذكر'}</span>`:''}
        ${u.banned?'<span class="badge danger">محظور</span>':''}</div>
      <div class="desc">الرصيد: <b>${(u.balance_cents/100).toFixed(2)}$</b> — المحفظة: ${esc(u.wallet_type||'—')}
        ${u.wallet_address?'<br>العنوان: <code>'+esc(u.wallet_address)+'</code>':''}<br>
        إحالات: ${u.referral_count} — طلبات سحب: ${u.withdrawal_requests||0}</div>
      <div class="row">
        <button class="act" onclick="openUser(${u.telegram_id})">تفاصيل</button>
        <button class="act ${u.banned?'ok':'danger'}" onclick="toggleBan(${u.telegram_id},${u.banned?0:1})">${u.banned?'إلغاء الحظر':'حظر'}</button>
        <a class="act ghost" href="/api/users/${u.telegram_id}/ledger.csv" target="_blank">كشف CSV</a>
      </div>
      <div id="detail-${u.telegram_id}"></div>
    </div>`).join('') + `</div>` : `<div class="empty">لا يوجد مستخدمون.</div>`;  if(state.user) await openUser(state.user, true);
}
async function openUser(id, keepScroll){
  state.user = id;
  const [detail, ledger] = await Promise.all([api('/api/users/'+id), api('/api/users/'+id+'/ledger?limit=200')]);
  const u = detail.user;
  const logs = detail.logs.map(l=>`<li>${esc(l.created_at)} — ${(l.amount_cents/100).toFixed(2)}$ — ${esc(l.reason||'—')}</li>`).join('');
  const tasks = detail.tasks.map(t=>`<li>${esc(t.created_at)} — ${statusBadge(t.status)} ${t.category?'· '+esc(t.category):''} — ${t.points||0} نقطة ${t.image_path?`— <a href="/media/${encodeURIComponent(t.image_path)}" target="_blank">صورة</a>`:''}</li>`).join('');
  const wd = detail.withdrawals.map(w=>`<li>#${w.id} — ${(w.amount_cents/100).toFixed(2)}$ — ${esc(w.status)} — ${esc(w.created_at||'')}</li>`).join('');
  const led = (ledger.events||[]).map(e=>`<tr>
    <td style="padding:6px">${esc(e.date||'')}</td>
    <td style="padding:6px">${esc(e.label||e.kind||'')}</td>
    <td style="padding:6px;direction:ltr">${(Number(e.amount_cents||0)/100).toFixed(2)}$</td>
    <td style="padding:6px;direction:ltr"><b>${(Number(e.running_balance_cents||0)/100).toFixed(2)}$</b></td>
  </tr>`).join('');
  $(`detail-${id}`).innerHTML = `
    <div class="decide" style="margin-top:12px">
      <div class="line1">
        <b>الرصيد: ${(u.balance_cents/100).toFixed(2)}$</b> — النقاط: ${detail.points}
        — مقبولة ${detail.summary.accepted} | مرفوضة ${detail.summary.rejected} | معلّقة ${detail.summary.pending}
      </div>
      <div class="line1">
        <input id="balAmount-${id}" type="number" step="0.01" value="${(u.balance_cents/100).toFixed(2)}" style="width:120px" title="المبلغ بالدولار">
        <input id="balReason-${id}" placeholder="السبب (مطلوب للخصم / الإضافة)" style="flex:1;min-width:180px">
        <button class="act ok" onclick="setBalance(${id},'set')">تعيين</button>
        <button class="act" onclick="setBalance(${id},'add')">إضافة</button>
        <button class="act warn" onclick="setBalance(${id},'subtract')">خصم</button>
        <button class="act danger" onclick="setBalance(${id},'clear')">تصفير الرصيد</button>
      </div>
      <div class="line1" style="margin-top:8px">
        <a class="act ghost" href="/api/users/${id}/ledger.csv" target="_blank">تنزيل كشف الحساب CSV</a>
        <button class="act ghost" onclick="notifyUser(${id})">إرسال إشعار لهذا المستخدم</button>
      </div>
      <div class="line2">
        <details open><summary>كشف الحساب (${ledger.count||0}) — رصيد افتتاحي ${(Number(ledger.opening_balance_cents||0)/100).toFixed(2)}$ / ختامي ${(Number(ledger.closing_balance_cents||0)/100).toFixed(2)}$</summary>
          ${(ledger.events||[]).length ? `<div style="overflow:auto"><table style="width:100%;border-collapse:collapse">
            <tr><th style="text-align:right;padding:6px">التاريخ</th><th>الحركة</th><th>المبلغ</th><th>الرصيد بعد الحركة</th></tr>${led}
          </table></div>` : '<div class="empty">لا توجد حركات.</div>'}
        </details>
        <details><summary>سجل الرصيد (${detail.logs.length})</summary><ul>${logs||'<li>لا يوجد</li>'}</ul></details>
        <details><summary>سجل المهام (${detail.tasks.length})</summary><ul>${tasks||'<li>لا يوجد</li>'}</ul></details>
        <details><summary>سجل السحوبات (${detail.withdrawals.length})</summary><ul>${wd||'<li>لا يوجد</li>'}</ul></details>
      </div>
    </div>`;
}
async function setBalance(id, mode){
  const amountInput = document.getElementById('balAmount-'+id);
  const reasonInput = document.getElementById('balReason-'+id);
  const reason = (reasonInput ? reasonInput.value : '').trim();
  if(mode === 'clear'){
    if(!confirm('تصفير رصيد المستخدم بالكامل؟')) return;
  } else {
    const amount = parseFloat(amountInput ? amountInput.value : '0');
    if(isNaN(amount) || amount <= 0) return toast('أدخل مبلغاً صحيحاً أكبر من صفر','err');
    if(!reason) return toast('اكتب سبب العملية أولاً','err');
  }
  const payload = {mode, reason};
  if(mode !== 'clear'){
    payload.amount = Math.round(parseFloat(amountInput.value) * 100);
  }
  try{
    const r = await api('/api/users/'+id+'/balance',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    toast(r.notified ? 'تم تعديل الرصيد وإرسال إشعار للمستخدم ✓' : 'تم تعديل الرصيد', 'ok');
    load();
  }catch(e){}
}
async function notifyUser(id){
  const text = prompt('اكتب نص الإشعار للمستخدم ' + id + ':');
  if(!text || !text.trim()) return;
  try{
    const r = await api('/api/broadcast',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:text.trim(), user_ids:[id]})});
    toast('تمت جدولة الإشعار','ok'); load();
  }catch(e){}
}
async function toggleBan(id, banned){
  if(!confirm(banned ? 'إيقاف هذا المستخدم عن استخدام البوت؟' : 'إلغاء إيقاف هذا المستخدم؟')) return;
  try{ await api(`/api/users/${id}?banned=${banned}`,{method:'PATCH'}); load(); }catch(e){}
}

/* ------------------------------------------------------------ الأكواد */
async function renderCodes(){
  const codes = await api('/api/codes');
  $('codes').innerHTML = `<div class="card">
      <div class="meta">أكواد الدخول المسموح بها — المستخدم مطالب برمز قبل أن يعمل البوت معه.</div>
      <div class="row">
        <input id="codeValue" placeholder="الكود (مثال #SF5124)">
        <input id="codeLabel" placeholder="اسم / ملاحظة">
        <input id="codeUses" type="number" value="1" min="0" placeholder="عدد الاستخدامات (0 = بلا حد)">
        <button class="act" onclick="addCode()">إضافة كود</button>
      </div></div>` +
    (codes.items.length ? codes.items.map(c=>`<div class="card">
      <div class="meta"><code>${esc(c.code)}</code> ${esc(c.label||'—')} — استُخدم ${c.uses} من ${c.max_uses||'∞'}
        ${c.telegram_id ? ' — مستخدم: '+c.telegram_id : ''} — ${esc(c.created_at)}
        ${c.active ? '' : '<span class="badge danger">معطّل</span>'}</div>
      <div class="row">
        <button class="act ${c.active?'warn':'ok'}" onclick="toggleCode('${c.code}',${c.active?0:1})">${c.active?'تعطيل':'تفعيل'}</button>
        <button class="act danger" onclick="deleteCode('${c.code}')">حذف</button>
      </div></div>`).join('') : `<div class="empty">لا توجد أكواد.</div>`);
}
async function addCode(){
  const body = {code:$('codeValue').value||'', label:$('codeLabel').value||'',
                max_uses:parseInt($('codeUses').value||'1',10)};
  try{ await api('/api/codes',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)}); toast('تمت إضافة الكود','ok'); load(); }catch(e){}
}
async function toggleCode(code, active){
  try{ await api(`/api/codes/${encodeURIComponent(code)}?active=${active}`,{method:'PATCH'}); load(); }catch(e){}
}
async function deleteCode(code){
  if(!confirm('حذف الكود '+code+'؟')) return;
  try{ await api(`/api/codes/${encodeURIComponent(code)}`,{method:'DELETE'}); toast('تم الحذف','ok'); load(); }catch(e){}
}

/* ------------------------------------------------------------ الأنواع */
async function renderCategories(){
  const cats = await api('/api/categories');
  $('categories').innerHTML = `<div class="card">
      <div class="meta">أنواع الصور ونقاطها — كل ${POINTS_PER_DOLLAR} نقطة = 1$. الحد اليومي 0 يعني بلا حد.</div>
      <div class="form-grid">
        <input id="catKey" placeholder="المفتاح (english_key)">
        <input id="catLabel" placeholder="الاسم بالعربية">
        <input id="catLabelEn" placeholder="الاسم بالإنجليزية">
        <input id="catIcon" placeholder="أيقونة" value="📸">
        <input id="catGroup" placeholder="المجموعة" value="عام">
        <input id="catThemeKey" placeholder="مفتاح المجموعة (nature)">
        <input id="catThemeTitle" placeholder="عنوان المجموعة (طبيعة ومناظر)">
        <input id="catMin" type="number" value="1" min="0" placeholder="أقل نقاط">
        <input id="catMax" type="number" value="1" min="0" placeholder="أعلى نقاط">
        <input id="catLimit" type="number" value="0" min="0" placeholder="الحد اليومي (0 = بلا حد)">
      </div>
      <div class="row" style="margin-top:10px">
        <button class="act" onclick="addCategory()">حفظ النوع</button>
      </div>
    </div>` +
    (cats.items.length ? `<div class="grid">` + cats.items.map(c=>`<div class="card">
      <div class="meta">${esc(c.icon)} <code>${esc(c.key)}</code> — ${esc(c.label_ar)} / ${esc(c.label_en)}</div>
      <div class="desc">${c.points_min}${c.points_max!==c.points_min?'-'+c.points_max:''} نقطة ·
        ${esc(c.group_name)} · يومي: ${c.daily_limit||'بلا حد'} · ${esc(c.gender||'any')}</div>
      <div class="row">
        <button class="act ${c.active?'warn':'ok'}" onclick="toggleCategory('${c.key}',${c.active?0:1})">${c.active?'تعطيل':'تفعيل'}</button>
        <button class="act danger" onclick="deleteCategory('${c.key}')">حذف</button>
      </div></div>`).join('') + `</div>` : `<div class="empty">لا توجد أنواع.</div>`);
}
async function addCategory(){
  const body = {
    key:$('catKey').value||'', label_ar:$('catLabel').value||'', label_en:$('catLabelEn').value||'',
    icon:$('catIcon').value||'📸', group_name:$('catGroup').value||'عام',
    theme_key:$('catThemeKey').value||'', theme_title:$('catThemeTitle').value||'',
    points_min:parseInt($('catMin').value||'1',10), points_max:parseInt($('catMax').value||'1',10),
    daily_limit:parseInt($('catLimit').value||'0',10)};
  try{ await api('/api/categories',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)}); toast('تم حفظ النوع','ok'); load(); }catch(e){}
}
async function toggleCategory(key, active){
  try{ await api(`/api/categories/${encodeURIComponent(key)}?active=${active}`,{method:'PATCH'}); load(); }catch(e){}
}
async function deleteCategory(key){
  if(!confirm('حذف النوع '+key+'؟')) return;
  try{ await api(`/api/categories/${encodeURIComponent(key)}`,{method:'DELETE'}); toast('تم الحذف','ok'); load(); }catch(e){}
}

/* ------------------------------------------------------------ مركز القيادة */
let _sse = null;
function startLive(){
  if(_sse) return;
  try{
    _sse = new EventSource('/api/stream');
    _sse.onmessage = (ev)=>{
      try{
        const d = JSON.parse(ev.data);
        const el = $('liveMeta');
        if(el) el.textContent = `مهام معلّقة: ${d.pending_tasks||0} · أوامر معلّقة: ${d.pending_commands||0} · ${new Date(d.time||Date.now()).toLocaleTimeString('ar-EG')}`;
      }catch(e){}
    };
    _sse.onerror = ()=>{ };
  }catch(e){}
}
async function renderCommandCenter(){
  const [sys, cmds, backup] = await Promise.all([api('/api/system'), api('/api/commands?limit=50'), api('/api/backup')]);
  const signature = JSON.stringify([sys.time, sys.warnings, (sys.processes||[]).map(p=>p.pid), (cmds.items||[]).map(c=>c.id+':'+c.status), backup.last_backup&&backup.last_backup.at, backup.row_counts]);
  if(!changed('commandCenter', signature)) return;
  const warn = (sys.warnings||[]).map(w=>`<div class="toast err" style="position:static;animation:none">${esc(w)}</div>`).join('');
  const procs = (sys.processes||[]).length ? `<table style="width:100%;border-collapse:collapse">
    <tr><th style="text-align:right;padding:6px">PID</th><th>العملية</th><th>مدة التشغيل</th></tr>
    ${(sys.processes||[]).map(p=>`<tr><td style="padding:6px"><code>${p.pid}</code></td><td style="padding:6px;word-break:break-all">${esc((p.cmd||'').slice(-120))}</td><td style="padding:6px">${Math.floor((p.uptime_seconds||0)/60)} د</td></tr>`).join('')}
  </table>` : `<div class="empty">لا توجد عمليات مرصودة (قد يكون psutil غير متاح).</div>`;
  const cmdRows = (cmds.items||[]).map(c=>{
    const p = typeof c.payload==='string'?c.payload:JSON.stringify(c.payload||{});
    return `<tr><td style="padding:6px"><code>${c.id}</code></td><td style="padding:6px">${esc(c.action)}</td><td style="padding:6px">${esc(c.status)}</td><td style="padding:6px;max-width:340px;word-break:break-word">${esc((p||'').slice(0,140))}</td><td style="padding:6px">${esc(c.created_at||'')}</td></tr>`;
  }).join('');
  $('commandCenter').innerHTML = `
    <div class="card">
      <div class="row" style="justify-content:space-between">
        <div>
          <div style="font-weight:700;font-size:16px">مركز القيادة</div>
          <div class="meta" id="liveMeta">اتصال حي عبر SSE — يتم التحديث تلقائياً</div>
        </div>
        <div class="row">
          <a class="act ghost" href="/api/export/users.csv">تصدير المستخدمين CSV</a>
          <button class="act ghost" onclick="load()">تحديث</button>
        </div>
      </div>
      ${warn}
    </div>
    <div class="grid">
      <div class="card">
        <div style="font-weight:700;margin-bottom:8px">حالة العاملات المحلية</div>
        ${procs}
        <div class="meta" style="margin-top:8px">المسار: <code>${esc(sys.db_path||'')}</code></div>
      </div>
      <div class="card">
        <div style="font-weight:700;margin-bottom:8px">????? ????? / ????? ??????????</div>
        <div class="meta">????? ??? ????? ????? ????? (???? ?? ?????). ???? ????????? ????? ??????? ??? ??? ?????????.</div>
        <div class="row" style="margin:8px 0">
          <button class="act ghost" type="button" onclick="setTemplate('?? ??? ????! ????? ?????? ? ???? ????? ????.')">?? ???</button>
          <button class="act ghost" type="button" onclick="setTemplate('?? ?????: ???? 3 ??? ??? ????? ????? ?????? ?????.')">?? ?????</button>
          <button class="act ghost" type="button" onclick="setTemplate('? ??? ?????? ?????? ????? ????? ????.')">? ?????</button>
        </div>
        <textarea id="bcText" rows="4" style="width:100%;margin-top:4px" placeholder="?? ???????: ????? ??????? ??????? ???????..."></textarea>
        <input id="bcIds" style="width:100%;margin-top:8px" placeholder="??????? ?????????? ?????? ?????? (???????) ????: 123,456">
        <div class="row" style="margin-top:8px">
          <button class="act" onclick="sendBroadcast()">????? ???????</button>
          <span class="muted">???????? ?? ??? ???????? ?????? ???? ?????.</span>
        </div>
      </div>
    </div>
    <div class="grid">
      <div class="card">
        <div style="font-weight:700;margin-bottom:8px">?? ????? ?????? ?????? ?????????</div>
        <div class="backup-box">
          <div class="kv"><span>??????? ????????</span><b>${esc((backup.targets_configured||[]).map(x=>x==='github'?'GitHub':'Telegram').join(' + ')||'??? ??????')}</b></div>
          <div class="kv"><span>??? ????</span><b>${backup.last_backup&&backup.last_backup.at?esc(backup.last_backup.at):'?? ????? ???'}</b></div>
          <div class="kv"><span>???? ??? ????</span><b>${backup.last_backup&&backup.last_backup.ok?'? ?????':(backup.last_backup&&backup.last_backup.at?'?? ????':'?')}</b></div>
          <div class="kv"><span>?????? ????????</span><b>${esc(Object.entries(backup.row_counts||{}).map(([k,v])=>k+':'+v).join(' ? '))}</b></div>
        </div>
        ${backup.last_backup&&backup.last_backup.error?'<div class="toast err" style="position:static;animation:none">'+esc(backup.last_backup.error)+'</div>':''}
        <div class="row" style="margin-top:10px">
          <button class="act" onclick="runBackup()">????? ???? ????</button>
          <button class="act warn" onclick="restoreBackup()">??????? ??????</button>
        </div>
        <div class="meta" style="margin-top:8px">????? ?????? AES-GCM ?????? ???????? ?? ???? ???? ?? ????? ????? ???????? ???????? ??? ??? ??????.</div>
      </div>
      <div class="card">
        <div style="font-weight:700;margin-bottom:8px">???? ??????? ???????</div>
        <div class="backup-box">
          <div class="kv"><span>????? ????????</span><b><code>${esc(sys.db_path||'')}</code></b></div>
          <div class="kv"><span>??? ?????</span><b>${Math.round((backup.db_bytes||0)/1024)} KB</b></div>
          <div class="kv"><span>??? ???</span><b>${esc((sys.time||'').slice(11,19))}</b></div>
        </div>
        <div class="meta" style="margin-top:8px">???? ?????? ?????? ?? ???? HttpOnly ??? ???? ?? ???????. ?????? ?????? ??????: <code>/panel</code></div>
      </div>
    </div>`;
}

function setTemplate(text){ const el=$('bcText'); if(el){ el.value=text; el.focus(); } }
async function runBackup(){
  try{
    const r = await api('/api/backup/run',{method:'POST'});
    toast(r.ok ? '?? ??? ???? ?????? ??: '+(r.targets||[]).join(', ') : '??? ?????: '+(r.error||''), r.ok?'ok':'err');
    load();
  }catch(e){}
}
async function restoreBackup(){
  if(!confirm('???? ??????? ???????? ??????? ????? ???? ?????? ?????. ?? ??? ??????')) return;
  try{
    const r = await api('/api/backup/restore',{method:'POST'});
    toast(r.restored ? '??? ????????? ?? '+r.source : '?? ??????: '+(r.reason||''), r.ok?'ok':'err');
    load();
  }catch(e){}
}
async function doLogout(){
  try{ await fetch('/logout',{method:'POST'}); }catch(e){}
  location.replace('/login');
}
async function sendBroadcast(){
  const text = $('bcText').value.trim();
  if(!text) return toast('اكتب نص الإشعار أولاً','err');
  const idsRaw = $('bcIds').value.trim();
  const user_ids = idsRaw ? idsRaw.split(/[ ,\n]+/).map(x=>x.trim()).filter(Boolean) : undefined;
  const msg = user_ids ? `إرسال إلى ${user_ids.length} مستخدم؟` : 'إرسال إلى كل المستخدمين غير المحظورين؟';
  if(!confirm(msg)) return;
  try{
    const r = await api('/api/broadcast',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text, user_ids})});
    toast(`تمت جدولة الإشعار لـ ${r.sent} مستخدم`,'ok');
    $('bcText').value=''; $('bcIds').value='';
    load();
  }catch(e){}
}

/* ------------------------------------------------------------ سجل العمليات */
async function renderAudit(){
  const data = await api('/api/audit');
  const signature = JSON.stringify(data.items.map(x=>x.id));
  if(!changed('audit', signature)) return;
  $('audit').innerHTML = `<div class="card">
      <div class="meta">كل عملية حساسة نفّذتها من اللوحة تُسجّل هنا مع وقتها وهدفها.</div>
    </div>` + (data.items.length ? data.items.map(x=>`
      <div class="card">
        <div class="meta"><span class="badge info">${esc(x.action)}</span>
          <span class="badge">${esc(x.target||'—')}</span> — ${esc(x.created_at)}</div>
        <div class="desc">${esc(x.detail||'—')}</div>
      </div>`).join('') : `<div class="empty">لا توجد عمليات مسجّلة بعد.</div>`);
}

/* ------------------------------------------------------------ التشغيل */
document.querySelectorAll('#tabs button').forEach(b=>b.onclick = ()=>{
  document.querySelectorAll('#tabs button').forEach(x=>x.classList.remove('active'));
  b.classList.add('active');
  state.tab = b.dataset.tab;
  document.querySelectorAll('.tab').forEach(t=>t.classList.add('hidden'));
  $(state.tab).classList.remove('hidden');
  load();
});

if('serviceWorker' in navigator){navigator.serviceWorker.register('/sw.js').catch(()=>{});}
load().catch(()=>{});
startLive();
setInterval(async()=>{
  if(document.hidden || isTyping()) return;
  try{ await load(); }catch(e){}
}, 4000);
document.addEventListener('visibilitychange', ()=>{
  if(!document.hidden) load().catch(()=>{});
});
</script>
</body>
</html>"""


def _media_url(path: str | None) -> str:
    return str(Path(path).name) if path else ""


def _csv_response(filename: str, fieldnames: list[str], rows: list[dict]) -> StreamingResponse:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in fieldnames})
    output.seek(0)
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv; charset=utf-8", headers=headers)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    try:
        await verify_admin(request)
    except HTTPException:
        return RedirectResponse(url="/login")
    return PAGE


@app.get(f"/{PANEL_SLUG}", response_class=HTMLResponse)
async def panel_entry(request: Request):
    """الرابط المخصص السهل للهاتف، محمي بنفس كلمة المرور."""
    try:
        await verify_admin(request)
    except HTTPException:
        return RedirectResponse(url=f"/login?next=/{PANEL_SLUG}")
    return PAGE


@app.get("/api/backup")
def backup_status() -> dict:
    """حالة الحفظ الدائم والنسخ الاحتياطي دون كشف أي أسرار."""
    data = db_persistence.status()
    with store.connect() as connection:
        counts = {}
        for table in ("users", "tasks", "balance_logs", "withdrawals", "commands", "admin_actions"):
            counts[table] = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    data["row_counts"] = counts
    data["ok"] = bool(data["targets_configured"]) and data["last_backup"].get("ok", False)
    return data


@app.post("/api/backup/run")
def backup_run() -> dict:
    """إنشاء نسخة مشفّرة فورية في GitHub وTelegram."""
    result = db_persistence.run_backup("manual", force=True)
    store.add_admin_action("نسخة احتياطية", "manual", json.dumps(result, ensure_ascii=False))
    return result


@app.post("/api/backup/restore")
def backup_restore() -> dict:
    """استعادة قاعدة البيانات من أحدث نسخة مشفّرة (تُفضَّل الأحدث عند التعارض)."""
    restored = db_persistence.restore_latest(force=True)
    store.add_admin_action("استعادة نسخة", "latest", json.dumps(restored, ensure_ascii=False))
    return restored


@app.get("/api/stats")
def stats() -> dict:
    """أرقام لحظية للوحة."""
    today = store.stats()
    with store.connect() as connection:
        pending = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(points), 0) FROM tasks WHERE status = 'pending'"
        ).fetchone()
        accepted = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(points), 0) FROM tasks WHERE status = 'accepted'"
        ).fetchone()
        paid = connection.execute(
            "SELECT COUNT(*) FROM withdrawals WHERE status = 'requested'"
        ).fetchone()
    return {
        "pending_tasks": pending[0],
        "pending_points": pending[1],
        "accepted_today": accepted[0],
        "paid_points": accepted[1],
        "users": today["users"],
        "pending_withdrawals": paid[0],
        "points_per_dollar": POINTS_PER_DOLLAR,
        "wrong_category_penalty_cents": WRONG_CATEGORY_PENALTY_CENTS,
        "daily_min_images": DAILY_MIN_IMAGES,
        "daily_penalty_percent": DAILY_PENALTY_PERCENT,
    }


@app.get("/api/audit")
def audit() -> dict:
    """سجل العمليات الحساسة التي نفّذها المالك من اللوحة."""
    return {"items": store.list_admin_actions(limit=200)}


@app.get("/api/system")
def system_status() -> dict:
    """حالة محلية آمنة للعاملات دون كشف أي أسرار."""
    import time

    procs = []
    try:
        import psutil  # type: ignore

        for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
            try:
                cmd = " ".join(p.info.get("cmdline") or [])
            except Exception:
                cmd = ""
            low = cmd.lower()
            if any(
                marker in low
                for marker in ("run_all.py", "bot_adapter.py", "pyrogram_client.py", "dashboard.py")
            ):
                procs.append(
                    {
                        "pid": p.info["pid"],
                        "name": p.info.get("name") or "",
                        "cmd": cmd[-260:],
                        "uptime_seconds": max(
                            0, int(time.time() - float(p.info.get("create_time") or time.time()))
                        ),
                    }
                )
    except Exception:
        # psutil غير متاح: نرجع حالة جزئية دون فشل.
        procs = []

    pyros = [p for p in procs if "pyrogram_client.py" in p["cmd"].lower()]
    bots = [p for p in procs if "bot_adapter.py" in p["cmd"].lower()]
    warnings = []
    if len(pyros) > 1:
        warnings.append("يوجد أكثر من عميل Pyrogram يعمل محلياً؛ قد يسبب AUTH_KEY_DUPLICATED.")
    if procs and not bots:
        warnings.append("لا يوجد bot_adapter.py يعمل حالياً.")
    if procs and not pyros:
        warnings.append("لا يوجد pyrogram_client.py يعمل حالياً.")
    return {
        "ok": True,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "processes": procs,
        "warnings": warnings,
        "db_path": str(store.DB_PATH),
        "media_dir": str(store.MEDIA_DIR),
        "persistence": db_persistence.status(),
    }


@app.get("/api/messages")
def messages() -> dict:
    return {"items": store.list_messages(limit=100), "stats": store.stats()}


@app.get("/api/commands")
def commands(status: str | None = None, limit: int = Query(200, ge=1, le=1000)) -> dict:
    """قائمة الأوامر الداخلية (إشعارات/إجراءات) لمراقبة التنفيذ."""
    return {"items": store.list_commands(limit=limit, status=status or None)}


@app.get("/api/export/users.csv")
def export_users_csv():
    items = store.list_users(limit=5000)
    totals = store.withdrawal_totals_by_user()
    rows = []
    for item in items:
        summary = totals.get(item["telegram_id"], {})
        rows.append(
            {
                "telegram_id": item["telegram_id"],
                "username": item.get("username") or "",
                "language": item.get("language") or "",
                "wallet_type": item.get("wallet_type") or "",
                "wallet_address": item.get("wallet_address") or "",
                "balance_cents": item.get("balance_cents") or 0,
                "balance_usd": f"{int(item.get('balance_cents') or 0) / 100:.2f}",
                "points_total": store.user_points_total(item["telegram_id"]),
                "referral_count": item.get("referral_count") or 0,
                "withdrawal_requests": summary.get("requests", 0),
                "withdrawn_cents": summary.get("total_cents", 0),
                "banned": item.get("banned") or 0,
                "created_at": item.get("created_at") or "",
            }
        )
    return _csv_response(
        "users_export.csv",
        [
            "telegram_id",
            "username",
            "language",
            "wallet_type",
            "wallet_address",
            "balance_cents",
            "balance_usd",
            "points_total",
            "referral_count",
            "withdrawal_requests",
            "withdrawn_cents",
            "banned",
            "created_at",
        ],
        rows,
    )


@app.post("/api/broadcast")
def broadcast(body: dict) -> dict:
    """إرسال إشعار لمستخدم واحد أو لعدة مستخدمين عبر قائمة أوامر البوت."""
    text = str(body.get("text", "")).strip()
    if not text:
        raise HTTPException(status_code=400, detail="نص الإشعار مطلوب")
    user_ids = body.get("user_ids")
    targets: list[int] = []
    if isinstance(user_ids, list) and user_ids:
        for raw in user_ids:
            try:
                targets.append(int(raw))
            except (TypeError, ValueError):
                continue
    else:
        targets = [int(u["telegram_id"]) for u in store.list_users(limit=5000) if not u.get("banned")]
    if not targets:
        raise HTTPException(status_code=400, detail="لا يوجد مستخدمون مستهدفون")
    sent = 0
    for uid in targets[:5000]:
        store.add_command(None, "bot", "notify", {"user_id": uid, "text": text})
        sent += 1
    store.add_admin_action("إشعار جماعي", f"{sent} مستخدم", text[:200])
    return {"ok": True, "sent": sent}


@app.get("/api/stream")
async def stream():
    """قناة تحديث حي (SSE) لإبقاء اللوحة متصلة دون استطلاع فقط."""

    async def gen():
        while True:
            payload = {
                "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "pending_tasks": store.stats().get("pending_tasks", 0),
                "pending_commands": store.stats().get("pending_commands", 0),
            }
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            await asyncio.sleep(3)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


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
    store.add_admin_action("إجراء وارد", message_id, name)
    return {"ok": True, "command_id": command_id}


@app.get("/api/tasks")
def tasks(status: str | None = None, category: str = "", query: str = "") -> dict:
    items = store.list_tasks(status=status or None, limit=100)
    if category:
        items = [item for item in items if item.get("category") == category]
    if query:
        needle = query.strip().lower()
        items = [
            item
            for item in items
            if needle in str(item.get("id", "")).lower()
            or needle in str(item.get("user_id", ""))
            or needle in str(item.get("username", "")).lower()
            or needle in str(item.get("description", "")).lower()
        ]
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


def _review_and_notify(
    task_id: str, decision: str, note: str, points, penalty_cents: int
) -> tuple[dict | None, str | None]:
    """مراجعة مهمة واحدة وإشعار صاحبها؛ تُعيد (النتيجة، سبب الفشل)."""
    existing = store.get_task(task_id)
    if not existing:
        return None, "not_found"
    requested_points = existing["points"] if points is None else max(0, int(points))
    task = store.review_task(task_id, decision, note, points, penalty_cents)
    if not task:
        return None, "already_reviewed"
    from i18n import T, lang_of

    user = store.get_user(task["user_id"])
    if not user:
        return None, "user_missing"
    language = user["language"] if user["language"] in T else "ar"
    amount = f"{task['reward_cents'] / 100:.2f}"
    daily_penalty = max(0, requested_points - task.get("points", 0))
    if decision == "accepted":
        if task.get("points"):
            if daily_penalty:
                text = T[language]["accepted_points_penalty"].format(
                    points=task["points"],
                    amount=amount,
                    penalty=daily_penalty,
                    min=DAILY_MIN_IMAGES,
                )
            else:
                text = T[language]["accepted_points"].format(points=task["points"], amount=amount)
        else:
            text = T[language]["accepted"].format(amount=amount)
    elif penalty_cents:
        text = T[language]["rejected_penalty"].format(
            reason=note or T[language]["rejected"],
            penalty=f"{penalty_cents / 100:.2f}",
        )
    else:
        text = (
            T[language]["rejected_reason"].format(reason=note)
            if note
            else T[language]["rejected"]
        )
    store.add_command(
        None,
        "bot",
        "notify",
        {"user_id": task["user_id"], "text": text},
    )
    store.add_admin_action(
        "مراجعة مهمة",
        task_id,
        f"{decision} — {task.get('points', 0)} نقطة — {note or 'بدون ملاحظة'}",
    )
    return (
        {
            "ok": True,
            "status": decision,
            "points": task.get("points", 0),
            "amount": amount,
            "penalty_cents": penalty_cents,
            "daily_penalty_points": daily_penalty if decision == "accepted" else 0,
        },
        None,
    )


@app.post("/api/tasks/review")
def review_task(body: dict) -> dict:
    task_id = str(body.get("task_id", ""))
    decision = str(body.get("decision", ""))
    if decision not in {"accepted", "rejected"}:
        raise HTTPException(status_code=400, detail="قرار غير معروف")
    note = str(body.get("note", "")).strip()
    if not store.get_task(task_id):
        raise HTTPException(status_code=404, detail="المهمة غير موجودة")
    points = body.get("points")
    if points is not None:
        try:
            points = int(points)
        except (TypeError, ValueError):
            points = None
    penalty_cents = 0
    if decision == "rejected":
        try:
            penalty_points = int(body.get("penalty_points", 0))
        except (TypeError, ValueError):
            penalty_points = 0
        penalty_points = max(0, min(penalty_points, 1000))
        penalty_cents = store.points_to_cents(penalty_points)
        if not penalty_cents:
            try:
                penalty_cents = max(0, int(body.get("penalty_cents", 0)))
            except (TypeError, ValueError):
                penalty_cents = 0
        penalty_cents = min(penalty_cents, WRONG_CATEGORY_PENALTY_CENTS * 5)
    result, error = _review_and_notify(task_id, decision, note, points, penalty_cents)
    if error == "not_found":
        raise HTTPException(status_code=404, detail="المهمة غير موجودة")
    if error == "already_reviewed":
        raise HTTPException(status_code=409, detail="تمت مراجعة هذه المهمة مسبقاً")
    if error:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    return result


@app.post("/api/tasks/bulk-review")
def bulk_review(body: dict) -> dict:
    """مراجعة عدة مهام دفعة واحدة؛ كل مهمة تُقيّم على حدة ولا يُفشل الباقي."""
    ids = body.get("task_ids")
    if not isinstance(ids, list) or not ids:
        raise HTTPException(status_code=400, detail="اختر مهمة واحدة على الأقل")
    decision = str(body.get("decision", ""))
    if decision not in {"accepted", "rejected"}:
        raise HTTPException(status_code=400, detail="قرار غير معروف")
    note = str(body.get("note", "")).strip()
    done = failed = 0
    for raw in ids[:100]:
        task_id = str(raw)
        existing = store.get_task(task_id)
        points = existing["points"] if existing else None
        result, error = _review_and_notify(task_id, decision, note, points, 0)
        if error:
            failed += 1
        else:
            done += 1
    return {"ok": True, "done": done, "failed": failed}


@app.delete("/api/tasks/{task_id}")
def task_delete(task_id: str) -> dict:
    """حذف المهمة من اللوحة فقط (لا يُحذف شيء من تليجرام)."""
    task = store.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="المهمة غير موجودة")
    path = task.get("file_path")
    store.delete_task(task_id)
    if path:
        try:
            file_path = Path(path)
            if file_path.exists() and file_path.parent in (store.MEDIA_DIR, store.STOCK_DIR):
                file_path.unlink()
        except OSError:
            pass
    store.add_admin_action("حذف مهمة", task_id, "حذف من اللوحة فقط")
    return {"ok": True}


@app.get("/api/users/{telegram_id}")
def user_detail(telegram_id: int) -> dict:
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="???????? ??? ?????")
    tasks = store.list_user_tasks(telegram_id, limit=100)
    for item in tasks:
        path = item.get("file_path")
        if not path and item.get("stock_id"):
            stock = store.get_stock(item["stock_id"])
            path = stock["file_path"] if stock else None
        item["image_path"] = _media_url(path)
    return {
        "user": user,
        "points": store.user_points_total(telegram_id),
        "tasks": tasks,
        "withdrawals": store.list_withdrawals(user_id=telegram_id, limit=100),
        "logs": store.balance_logs(telegram_id, limit=100),
        "summary": store.user_task_summary(telegram_id),
    }


@app.get("/api/users/{telegram_id}/ledger")
def user_ledger(telegram_id: int, limit: int = Query(1000, ge=1, le=5000)) -> dict:
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="???????? ??? ?????")
    events = store.user_ledger(telegram_id, limit=limit)
    opening = 0
    if events:
        oldest = events[-1]
        opening = int(oldest.get("running_balance_cents", 0)) - int(oldest.get("amount_cents", 0))
    return {
        "user": user,
        "opening_balance_cents": opening,
        "closing_balance_cents": int(user["balance_cents"]),
        "events": events,
        "count": len(events),
    }


@app.get("/api/users/{telegram_id}/ledger.csv")
def user_ledger_csv(telegram_id: int, limit: int = Query(5000, ge=1, le=10000)):
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="???????? ??? ?????")
    events = list(reversed(store.user_ledger(telegram_id, limit=limit)))
    rows = []
    for item in events:
        rows.append({
            "date": item.get("date", ""),
            "kind": item.get("kind", ""),
            "label": item.get("label", ""),
            "amount_cents": item.get("amount_cents", 0),
            "amount_usd": f"{int(item.get('amount_cents', 0)) / 100:.2f}",
            "running_balance_cents": item.get("running_balance_cents", 0),
            "running_balance_usd": f"{int(item.get('running_balance_cents', 0)) / 100:.2f}",
            "ref": item.get("ref", ""),
        })
    return _csv_response(
        f"user_{telegram_id}_ledger.csv",
        ["date", "kind", "label", "amount_cents", "amount_usd", "running_balance_cents", "running_balance_usd", "ref"],
        rows,
    )


@app.patch("/api/users/{telegram_id}/balance")
def user_balance(telegram_id: int, body: dict) -> dict:
    """تعديل الرصيد: تعيين / إضافة / خصم / تصفير — مع تسجيل السبب وإشعار المستخدم."""
    mode = str(body.get("mode", "add"))
    reason = str(body.get("reason", "")).strip()
    try:
        amount = int(body.get("amount", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="قيمة المبلغ غير صحيحة")
    before = store.get_user(telegram_id)
    if not before:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    if mode == "set":
        if amount < 0:
            raise HTTPException(status_code=400, detail="المبلغ لا يمكن أن يكون سالباً")
        user = store.set_balance(telegram_id, amount, reason)
    elif mode == "clear":
        user = store.clear_balance(telegram_id, reason or "تصفير الرصيد")
    elif mode in ("add", "subtract", "deduct"):
        delta = abs(amount) if mode == "add" else -abs(amount)
        user = store.adjust_balance(telegram_id, delta, reason)
    else:
        raise HTTPException(status_code=400, detail="نمط تعديل غير معروف")
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    difference = int(user["balance_cents"]) - int(before["balance_cents"])
    notified = False
    if difference:
        from i18n import T, lang_of

        language = lang_of(user.get("language"))
        text = T[language]["balance_changed"].format(
            change=f"{difference / 100:+.2f}$",
            balance=f"{user['balance_cents'] / 100:.2f}",
            reason=reason or T[language]["no_reason"],
        )
        store.add_command(None, "bot", "notify", {"user_id": telegram_id, "text": text})
        notified = True
    store.add_admin_action(
        "تعديل رصيد",
        str(telegram_id),
        f"{mode} — {amount / 100:.2f}$ — {reason or 'بدون سبب'}",
    )
    return {
        "ok": True,
        "balance_cents": user["balance_cents"],
        "difference_cents": difference,
        "notified": notified,
        "logs": store.balance_logs(telegram_id),
    }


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
    store.add_admin_action("رفع صورة مخزون", stock_id, label or "بدون وصف")
    return {"ok": True, "id": stock_id}


@app.patch("/api/stock/{stock_id}")
def stock_toggle(stock_id: str, active: int = 1) -> dict:
    with store.connect() as connection:
        cursor = connection.execute(
            "UPDATE stock_images SET active = ? WHERE id = ?", (int(bool(active)), stock_id)
        )
    if not cursor.rowcount:
        raise HTTPException(status_code=404, detail="الصورة غير موجودة")
    store.add_admin_action("تفعيل صورة مخزون" if active else "تعطيل صورة مخزون", stock_id)
    return {"ok": True}


@app.delete("/api/stock/{stock_id}")
def stock_delete(stock_id: str) -> dict:
    """حذف صورة من المخزون (مع ملفها)."""
    stock = store.get_stock(stock_id)
    if not stock:
        raise HTTPException(status_code=404, detail="الصورة غير موجودة")
    if not store.delete_stock(stock_id):
        raise HTTPException(status_code=404, detail="الصورة غير موجودة")
    try:
        path = Path(stock["file_path"])
        if path.exists() and path.parent == store.STOCK_DIR:
            path.unlink()
    except OSError:
        pass
    store.add_admin_action("حذف صورة مخزون", stock_id)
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
    store.add_admin_action("إيقاف مستخدم" if banned else "إلغاء إيقاف", str(telegram_id))
    return {"ok": True}


@app.get("/api/codes")
def codes_list() -> dict:
    return {"items": store.list_access_codes()}


@app.post("/api/codes")
def codes_add(body: dict) -> dict:
    code = str(body.get("code", "")).strip()
    if not code:
        raise HTTPException(status_code=400, detail="الكود مطلوب")
    max_uses = body.get("max_uses", 1)
    try:
        max_uses = int(max_uses)
    except (TypeError, ValueError):
        max_uses = 1
    created = store.add_access_code(code, str(body.get("label", "")), max_uses)
    if not created:
        raise HTTPException(status_code=400, detail="صيغة الكود غير صحيحة")
    store.add_admin_action("إضافة كود", code, f"استخدامات: {max_uses}")
    return {"ok": True, "item": created}


@app.patch("/api/codes/{code}")
def codes_toggle(code: str, active: int = 1) -> dict:
    if not store.set_access_code_active(code, bool(active)):
        raise HTTPException(status_code=404, detail="الكود غير موجود")
    store.add_admin_action("تفعيل كود" if active else "تعطيل كود", code)
    return {"ok": True}


@app.delete("/api/codes/{code}")
def codes_delete(code: str) -> dict:
    if not store.delete_access_code(code):
        raise HTTPException(status_code=404, detail="الكود غير موجود")
    store.add_admin_action("حذف كود", code)
    return {"ok": True}


@app.get("/api/categories")
def categories_list() -> dict:
    return {"items": store.list_categories(active_only=False)}


@app.post("/api/categories")
def categories_save(body: dict) -> dict:
    key = str(body.get("key", "")).strip()
    label = str(body.get("label_ar", "")).strip()
    if not key or not label:
        raise HTTPException(status_code=400, detail="المفتاح والاسم بالعربية مطلوبان")

    def _int(name: str, default: int) -> int:
        try:
            return int(body.get(name, default))
        except (TypeError, ValueError):
            return default

    item = store.upsert_category(
        key,
        label,
        str(body.get("label_en", "")),
        str(body.get("icon", "📸")),
        str(body.get("group_name", "عام")),
        _int("points_min", 1),
        _int("points_max", 1),
        _int("daily_limit", 0),
        bool(body.get("active", True)),
        str(body.get("theme_key", "")),
        str(body.get("theme_title", "")),
    )
    if not item:
        raise HTTPException(status_code=400, detail="تعذّر حفظ النوع")
    store.add_admin_action("حفظ نوع صورة", key, f"{label} — {item['points_min']}-{item['points_max']} نقطة")
    return {"ok": True, "item": item}


@app.patch("/api/categories/{key}")
def categories_toggle(key: str, active: int = 1) -> dict:
    if not store.set_category_active(key, bool(active)):
        raise HTTPException(status_code=404, detail="النوع غير موجود")
    store.add_admin_action("تفعيل نوع" if active else "تعطيل نوع", key)
    return {"ok": True}


@app.delete("/api/categories/{key}")
def categories_delete(key: str) -> dict:
    if not store.delete_category(key):
        raise HTTPException(status_code=404, detail="النوع غير موجود")
    store.add_admin_action("حذف نوع", key)
    return {"ok": True}


@app.get("/api/withdrawals")
def withdrawals() -> dict:
    return {"items": store.list_withdrawals(limit=200)}


@app.patch("/api/withdrawals/{withdrawal_id}")
def withdrawal_status(withdrawal_id: int, status: str = "paid") -> dict:
    if status not in {"paid", "rejected"}:
        raise HTTPException(status_code=400, detail="حالة غير معروفة")
    existing = next(
        (item for item in store.list_withdrawals(limit=500) if int(item["id"]) == withdrawal_id),
        None,
    )
    result = store.set_withdrawal_status(withdrawal_id, status)
    if not result:
        raise HTTPException(status_code=404, detail="طلب السحب غير موجود")
    notified = False
    if existing and existing.get("status") == "requested":
        from i18n import T, lang_of

        user = store.get_user(int(result["user_id"]))
        if user:
            language = lang_of(user.get("language"))
            amount = f"{int(result['amount_cents']) / 100:.2f}"
            if status == "paid":
                text = T[language]["withdraw_paid"].format(id=withdrawal_id, amount=amount)
            else:
                text = T[language]["withdraw_rejected"].format(
                    id=withdrawal_id,
                    amount=amount,
                    balance=f"{int(user['balance_cents']) / 100:.2f}",
                )
            store.add_command(
                None, "bot", "notify", {"user_id": int(result["user_id"]), "text": text}
            )
            notified = True
    store.add_admin_action(
        "سحب",
        str(withdrawal_id),
        f"{status} — مستخدم {result['user_id']} — {result['amount_cents'] / 100:.2f}$",
    )
    return {"ok": True, "notified": notified}


app.mount("/media", StaticFiles(directory=str(store.MEDIA_DIR)), name="media")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=DASHBOARD_PORT)


if __name__ == "__main__":
    main()
