"""لوحة تحكم محلية احترافية: مراجعة المهام، المخزون، المستخدمون، السحوبات، الأكواد، الأنواع."""

import asyncio
import csv
import hmac
import io
import json
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse, RedirectResponse, JSONResponse

import db_persistence
import media_storage
import store
from config import (
    ADMIN_TOKEN,
    BOT_TOKEN,
    BOT_USERNAME,
    DAILY_MIN_IMAGES,
    DAILY_PENALTY_PERCENT,
    DASHBOARD_PORT,
    PANEL_SLUG,
    POINTS_PER_DOLLAR,
    REFERRAL_REWARD_CENTS,
    REFERRALS_PER_REWARD,
    WRONG_CATEGORY_PENALTY_CENTS,
)

INSPECT_DIR = Path(__file__).resolve().parent / "inspect_out"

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
  html,body{max-width:100%;overflow-x:hidden}
  body{margin:0;background:radial-gradient(1200px 600px at 80% -10%,#16233f 0%,var(--bg) 55%);
    color:var(--text);font-family:"Segoe UI",Tahoma,"Noto Kufi Arabic",Arial,sans-serif;font-size:14px;line-height:1.6}
  header{position:sticky;top:0;z-index:20;display:flex;align-items:center;gap:14px;flex-wrap:wrap;
    padding:14px 22px;background:rgba(11,17,32,.86);backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
  .brand{font-size:19px;font-weight:700;display:flex;align-items:center;gap:9px}
  .brand span.logo{width:34px;height:34px;display:grid;place-items:center;border-radius:10px;
    background:linear-gradient(135deg,var(--brand),#7c3aed);font-size:18px}
  .live{margin-inline-start:auto;display:flex;align-items:center;gap:8px;color:var(--muted);font-size:12.5px}
  .dot{width:8px;height:8px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 4px rgba(34,197,94,.16)}
  main{padding:20px 22px 60px;max-width:1400px;margin:0 auto;min-width:0;width:100%}
  .stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(165px,100%),1fr));gap:12px;margin-bottom:18px}
  .stat{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);
    border-radius:var(--radius);padding:13px 15px;min-width:0}
  .stat .k{color:var(--muted);font-size:12px;display:flex;gap:6px;align-items:center}
  .stat .v{font-size:21px;font-weight:700;margin-top:2px;white-space:normal;overflow-wrap:anywhere;line-height:1.25}
  .stat .v small{font-size:12px;color:var(--muted);font-weight:500}
  .stat.ok .v{color:var(--ok)} .stat.warn .v{color:var(--warn)} .stat.brand .v{color:#93c5fd}
  .tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:16px}
  .tabs button{background:var(--panel);color:var(--muted);border:1px solid var(--line);padding:9px 15px;
    border-radius:999px;cursor:pointer;font:inherit;transition:.15s}
  .tabs button:hover{color:var(--text);border-color:#3b4c72}
  .tabs button.active{background:var(--brand);border-color:var(--brand);color:#fff;font-weight:600}
  .toolbar{display:flex;gap:9px;flex-wrap:wrap;align-items:flex-end;margin-bottom:14px}
  .field{display:flex;flex-direction:column;gap:5px;font-size:12px;color:var(--muted);min-width:0}
  .field input,.field select{min-width:0;width:100%}
  .form-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(165px,100%),1fr));gap:8px;margin-top:10px;min-width:0}
  .form-grid > *{min-width:0}
  .form-grid input,.form-grid select{width:100%;max-width:100%}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:15px;margin-bottom:12px;min-width:0;max-width:100%;overflow-wrap:anywhere}
  .card.flex{display:flex;gap:16px;align-items:flex-start}
  .card.flex > *{min-width:0}
  .card.flex img{margin:0}
  .meta{color:var(--muted);font-size:12.5px;margin-bottom:8px;display:flex;gap:8px;flex-wrap:wrap;align-items:center;min-width:0;overflow-wrap:anywhere;word-break:break-word}
  .meta > *{max-width:100%}
  .badge{background:var(--panel2);border:1px solid var(--line);padding:2px 9px;border-radius:999px;font-size:11.5px}
  .badge.ok{color:#86efac;border-color:#14532d;background:#0f2a1a}
  .badge.warn{color:#fcd34d;border-color:#78350f;background:#2a1f0c}
  .badge.danger{color:#fca5a5;border-color:#7f1d1d;background:#2a1414}
  .badge.info{color:#93c5fd;border-color:#1e3a8a;background:#111f3d}
  .desc{white-space:pre-wrap;margin:4px 0 10px;font-size:14.5px;overflow-wrap:anywhere;word-break:break-word;max-width:100%}
  img{max-width:min(280px,100%);max-height:210px;height:auto;border-radius:10px;display:block;border:1px solid var(--line)}
  button.act{background:var(--brand);color:#fff;border:0;border-radius:9px;padding:8px 14px;cursor:pointer;
    font:inherit;font-weight:600;transition:.15s;max-width:100%;white-space:normal;line-height:1.4}
  button.act:hover{filter:brightness(1.1)}
  button.act:disabled{opacity:.45;cursor:not-allowed}
  button.ok{background:var(--ok)} button.danger{background:var(--danger)} button.warn{background:var(--warn)}
  button.ghost{background:transparent;color:var(--muted);border:1px solid var(--line);font-weight:500}
  input,select,textarea{background:#0d1526;color:var(--text);border:1px solid var(--line);
    padding:8px 11px;border-radius:9px;font:inherit;outline:none;max-width:100%;min-width:0}
  input:focus,select:focus,textarea:focus{border-color:var(--brand);box-shadow:0 0 0 3px rgba(59,130,246,.16)}
  code{background:#0d1526;border:1px solid var(--line);padding:1px 7px;border-radius:6px;font-size:12.5px;
    max-width:100%;overflow-wrap:anywhere;word-break:break-word;white-space:normal;unicode-bidi:plaintext}
  .hidden{display:none}
  .empty{color:var(--muted);text-align:center;padding:26px;border:1px dashed var(--line);border-radius:var(--radius);overflow-wrap:anywhere}
  #toast{position:fixed;inset-block-end:22px;inset-inline-start:22px;z-index:50;display:flex;flex-direction:column;gap:8px}
  .toast{background:var(--panel2);border:1px solid var(--line);border-inline-start:4px solid var(--brand);
    padding:11px 15px;border-radius:10px;box-shadow:0 14px 34px rgba(0,0,0,.45);animation:slide .2s ease;
    max-width:calc(100vw - 44px);overflow-wrap:anywhere}
  .toast.ok{border-inline-start-color:var(--ok)} .toast.err{border-inline-start-color:var(--danger)}
  @keyframes slide{from{transform:translateY(8px);opacity:0}}
  .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(400px,100%),1fr));gap:12px;min-width:0}
  .grid > *{min-width:0}
  .decide{display:grid;gap:8px;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line);min-width:0}
  .decide .line1,.decide .line2{display:flex;gap:8px;align-items:center;flex-wrap:wrap;min-width:0}
  .decide input[type=number]{width:86px}
  .muted{color:var(--muted)}
  .row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;min-width:0}
  .backup-box{display:grid;gap:8px;min-width:0}
  .backup-box .kv{display:flex;justify-content:space-between;gap:10px;border-bottom:1px dashed var(--line);padding:5px 0;font-size:13px;flex-wrap:wrap;min-width:0}
  .backup-box .kv b{font-weight:600;overflow-wrap:anywhere;text-align:left;min-width:0;max-width:100%}
  textarea{resize:vertical}
  .chat-toolbar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px;min-width:0}
  .chat-toolbar input{flex:1 1 200px;min-width:0;max-width:100%}
  .chat-layout{display:grid;grid-template-columns:minmax(220px,300px) minmax(0,1fr);gap:12px;align-items:start;min-width:0}
  .chat-list{display:grid;gap:8px;max-height:75vh;overflow:auto;padding-inline-end:2px;min-width:0}
  .chat-item{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:10px 12px;cursor:pointer;transition:.15s;min-width:0;overflow-wrap:anywhere}
  .chat-item:hover{border-color:#3b4c72}
  .chat-item.active{border-color:var(--brand);background:#16233d}
  .chat-panel{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:12px;display:flex;flex-direction:column;gap:10px;min-width:0}
  .chat-head{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:flex-start}
  .profile-box{background:#0f182b;border:1px dashed var(--line);border-radius:10px;padding:8px 10px}
  .profile-box summary{cursor:pointer;font-weight:600;font-size:13px}
  .profile-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:4px 14px;margin-top:8px;min-width:0}
  .profile-grid > *{min-width:0}
  .profile-grid .kv{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;border-bottom:1px dashed var(--line);padding:4px 0;font-size:13px;min-width:0}
  .profile-grid .kv b{font-weight:600;overflow-wrap:anywhere;text-align:left;min-width:0;max-width:100%}
  .bubble{max-width:78%;border-radius:14px;padding:9px 12px;margin:6px 0;border:1px solid var(--line);word-break:break-word;overflow-wrap:anywhere;min-width:0}
  .bubble img{max-width:100%!important;height:auto}
  .bubble.in{background:#16233d;margin-inline-end:auto}
  .bubble.out{background:#0f2a1a;border-color:#14532d;margin-inline-start:auto}
  .bubble-head{display:flex;justify-content:space-between;gap:10px;font-size:11.5px;color:var(--muted);margin-bottom:3px}
  .bubble-foot{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:5px}
  .chat-timeline{max-height:52vh;overflow:auto;padding:8px;border:1px solid var(--line);border-radius:10px;background:#0b1323;display:flex;flex-direction:column}
  .reply-quote{display:flex;justify-content:space-between;align-items:center;gap:8px;background:#111f3d;border:1px solid #1e3a8a;border-radius:9px;padding:6px 10px;font-size:12.5px;flex-wrap:wrap}
  .reply-quote span{min-width:0;overflow-wrap:anywhere}
  .chat-compose{min-width:0}
  .chat-compose textarea{width:100%;margin-top:6px}
  .cat-off{opacity:.66;border-style:dashed}
  .cat-sec-head{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:16px 0 8px;padding:8px 12px;background:var(--panel2);border:1px solid var(--line);border-radius:10px}
  input.locked,select.locked{opacity:.72;cursor:not-allowed}
  .cat-form .form-grid label.field span{font-size:11.5px}
  @media (max-width:760px){
    .chat-layout{grid-template-columns:1fr}
    .chat-list{max-height:240px}
    .bubble{max-width:92%}
    .chat-timeline{max-height:45vh}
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
    <button data-tab="chats">المحادثات</button>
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
  <div id="chats" class="tab hidden"></div>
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
const state = {tab:'tasks', status:'pending', category:'', query:'', selected:new Set(), chatUser:null, replyTo:null, chatSearch:'', catEditing:null, catDraft:null, categories:[], users:[], referralInfo:null};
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
  return el && (el.tagName==='INPUT' || el.tagName==='TEXTAREA' || el.tagName==='SELECT');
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
  if(state.tab==='chats') return renderChats();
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
        <span class="badge">${x.source==='bot'?'بوت':(x.source==='direct'?('مستخدم · '+esc(x.kind||'رسالة')+(x.admin_read_at?'':' · جديدة')):'حساب شخصي')}</span>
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
  const [users] = await Promise.all([api('/api/users'), loadReferralInfo()]);
  state.users = users.items || [];
  const sigItems = users.items.map(u=>[u.telegram_id,u.username,u.full_name,u.balance_cents,u.banned,u.blocked_bot,u.last_seen_at,u.referral_count,u.referral_link?u.referral_link.code:'',u.referral_link?u.referral_link.reward_cents:0,u.referral_link?u.referral_link.uses:0]);
  const signature = JSON.stringify([(state.referralInfo||{}).link_prefix||'', ...sigItems]);
  if(!changed('users', signature)) return;
  const giftOptions = users.items.map(u=>`<option value="${u.telegram_id}">${esc(u.full_name||u.username||('مستخدم '+u.telegram_id))} — ${esc(u.telegram_id)} — ${(Number(u.balance_cents||0)/100).toFixed(2)}$</option>`).join('');
  const giftCard = `<div class="card" style="border-color:#14532d">
      <div style="font-weight:700;margin-bottom:6px">🎁 إضافة رصيد إضافي كهدية (فوق الرصيد الحالي)</div>
      <div class="meta">تُضاف قيمة الهدية إلى الرصيد السابق ولا تستبدله، ويصل المستخدم إشعار فوري بقيمة الهدية ورصيده الجديد.</div>
      <div class="row">
        <select id="giftUser" style="min-width:220px;max-width:100%">${giftOptions || '<option value="">لا يوجد مستخدمون</option>'}</select>
        <input id="giftAmount" type="number" min="0.01" step="0.01" placeholder="مثال: 1.00" style="width:130px" title="قيمة الهدية بالدولار">
        <input id="giftNote" placeholder="ملاحظة اختيارية تظهر في إشعار الهدية" style="flex:1;min-width:180px;max-width:100%">
        <button class="act ok" onclick="sendGift(null, this)" ${users.items.length?'':'disabled'}>🎁 إرسال الهدية</button>
      </div>
    </div>`;
  $('users').innerHTML = `<div class="toolbar">
      <span class="muted">إجمالي المستخدمين المسجّلين: <b>${users.items.length}</b></span>
      <button class="act ghost" onclick="syncUsers(this)">تحديث أسماء الحسابات من تيليجرام</button>
    </div>` + giftCard + (users.items.length ? `<div class="grid">` + users.items.map(u=>`
    <div class="card">
      <div class="meta"><b style="color:var(--text);font-size:14.5px">${esc(u.full_name||'—')}</b>
        ${u.username?`<span class="badge info">@${esc(u.username)}</span>`:'<span class="badge">بلا اسم مستخدم</span>'}
        <code>${esc(u.telegram_id)}</code> ${esc(u.language)}
        ${u.gender?`<span class="badge">${u.gender==='female'?'أنثى':'ذكر'}</span>`:''}
        ${u.banned?'<span class="badge danger">محظور</span>':''}
        ${u.blocked_bot?`<span class="badge warn" title="${esc(u.blocked_reason||'')}">تعذّر الوصول</span>`:''}
        ${u.consent_at?'':'<span class="badge warn">لم يكمل التسجيل</span>'}</div>
      <div class="desc">الرصيد: <b>${(u.balance_cents/100).toFixed(2)}$</b> — المحفظة: ${esc(u.wallet_type||'—')}
        ${u.wallet_address?'<br>العنوان: <code>'+esc(u.wallet_address)+'</code>':''}<br>
        إحالات: ${u.referral_count} — طلبات سحب: ${u.withdrawal_requests||0}
        ${u.last_seen_at?'<br>آخر نشاط: '+esc(u.last_seen_at):''}
        ${u.created_at?' — مسجّل: '+esc(u.created_at):''}</div>
      ${refBoxHtml(u, 'users')}
      <div class="row">
        <button class="act" onclick="openUser(${u.telegram_id})">تفاصيل</button>
        <button class="act ok" onclick="openChat(${u.telegram_id})">المحادثة</button>
        <button class="act ${u.banned?'ok':'danger'}" onclick="toggleBan(${u.telegram_id},${u.banned?0:1})">${u.banned?'إلغاء الحظر':'حظر'}</button>
        <a class="act ghost" href="/api/users/${u.telegram_id}/ledger.csv" target="_blank">كشف CSV</a>
      </div>
      <div id="detail-${u.telegram_id}"></div>
    </div>`).join('') + `</div>` : `<div class="empty">لا يوجد مستخدمون.</div>`);  if(state.user) await openUser(state.user, true);
}
async function loadReferralInfo(){
  if(state.referralInfo && state.referralInfo.link_prefix) return state.referralInfo;
  try{ state.referralInfo = await api('/api/referral-info'); }
  catch(e){ state.referralInfo = state.referralInfo || {bot_username:'', link_prefix:'', default_reward_cents:100}; }
  return state.referralInfo;
}
function refLinkFor(code){
  const prefix = (state.referralInfo||{}).link_prefix || '';
  if(!code || !prefix) return '';
  return prefix + encodeURIComponent(code);
}
function refBoxHtml(u, prefix){
  const info = state.referralInfo || {};
  const link = u.referral_link || null;
  const url = link ? refLinkFor(link.code) : '';
  const rewardCents = link ? Number(link.reward_cents||0) : Number(info.default_reward_cents||100);
  const reward = (rewardCents/100).toFixed(2);
  const safePrefix = String(prefix).replace(/[^a-z0-9_-]/gi,'');
  const safeCode = link ? String(link.code).replace(/[^a-z0-9]/gi,'') : '';
  return `<div class="decide" style="margin-top:8px">
    <div class="line1"><b>🔗 رابط الإحالة</b>
      ${link?'<span class="badge ok">فعّال · '+Number(link.uses||0)+' استخدام</span>':'<span class="badge warn">لم يُولَّد بعد</span>'}
      <span class="muted" style="font-size:12px">إحالات: ${Number(u.referral_count||0)}</span></div>
    ${link?`<div class="meta" style="direction:ltr;text-align:left;word-break:break-all;margin:0"><code>${esc(url||'—')}</code></div>`:''}
    <div class="line1">
      <label class="muted" style="font-size:12px">مكافأة كل إحالة ($):</label>
      <input id="refReward-${safePrefix}-${u.telegram_id}" type="number" min="0" step="0.01" value="${reward}" style="width:96px" title="كم يكسب هذا المستخدم عن كل إحالة مكتملة">
      <button class="act" onclick="generateReferral(${u.telegram_id},'${safePrefix}',false)">${link?'تحديث المكافأة':'توليد الرابط'}</button>
      ${link?`<button class="act ok" onclick="sendReferral(${u.telegram_id})">إرسال في المحادثة</button><button class="act ghost" onclick="copyReferral('${safeCode}')">نسخ</button><button class="act ghost" onclick="generateReferral(${u.telegram_id},'${safePrefix}',true)">رابط جديد</button>`:''}
    </div>
  </div>`;
}
async function generateReferral(id, prefix, rotate){
  const input = document.getElementById('refReward-'+prefix+'-'+id);
  const amount = parseFloat(input ? input.value : '0');
  if(isNaN(amount) || amount < 0) return toast('أدخل مبلغ مكافأة صحيحاً (0 أو أكثر)','err');
  if(amount > 10000) return toast('المكافأة كبيرة جداً (الحد 10000$)','err');
  if(rotate && !confirm('توليد رابط إحالة جديد؟ الرابط القديم لن يعمل للمستخدمين الجدد.')) return;
  try{
    await api('/api/users/'+id+'/referral-link',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reward_cents:Math.round(amount*100), rotate:!!rotate})});
    toast(rotate ? 'تم توليد رابط إحالة جديد ✓' : 'تم حفظ رابط الإحالة ومكافأة كل إحالة ✓','ok');
    lastRender.users = null; lastRender.chats = null; load();
  }catch(e){}
}
async function sendReferral(id){
  if(!confirm('إرسال رابط الإحالة إلى المستخدم '+id+' في محادثة البوت؟')) return;
  try{
    const r = await api('/api/users/'+id+'/referral-link/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});
    toast('تمت جدولة إرسال رابط الإحالة في المحادثة ✓','ok');
    lastRender.users = null; lastRender.chats = null; load();
  }catch(e){}
}
function copyReferral(code){
  const url = refLinkFor(code);
  if(!url) return toast('الرابط غير متاح — أعد توليده','err');
  if(navigator.clipboard && navigator.clipboard.writeText){
    navigator.clipboard.writeText(url).then(()=>toast('تم نسخ رابط الإحالة ✓','ok')).catch(()=>prompt('انسخ رابط الإحالة:', url));
  } else { prompt('انسخ رابط الإحالة:', url); }
}
async function syncUsers(btn){
  if(btn){ btn.disabled=true; btn.textContent='جارٍ المزامنة...'; }
  try{
    const r = await api('/api/users/sync',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});
    toast('تم فحص '+r.checked+' مستخدم — تحديث '+r.updated+' — فشل '+r.failed, r.updated?'ok':'');
  }catch(e){}
  if(btn){ btn.disabled=false; btn.textContent='تحديث أسماء الحسابات من تيليجرام'; }
  lastRender.users=null; load();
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
        <span class="muted" style="font-size:12.5px">المبلغ بالدولار (فقط المبلغ المطلوب إضافته أو خصمه، أو الرصيد الجديد عند التعيين):</span>
      </div>
      <div class="line1">
        <input id="balAmount-${id}" type="number" min="0" step="0.01" placeholder="مثال: 1.00" style="width:120px" title="المبلغ بالدولار">
        <input id="balReason-${id}" placeholder="السبب (مطلوب للخصم / الإضافة)" style="flex:1;min-width:180px">
        <button class="act ok" onclick="setBalance(${id},'set',this)">تعيين</button>
        <button class="act" onclick="setBalance(${id},'add',this)">إضافة</button>
        <button class="act warn" onclick="setBalance(${id},'subtract',this)">خصم</button>
        <button class="act danger" onclick="setBalance(${id},'clear',this)">تصفير الرصيد</button>
      </div>
      <div class="decide" style="margin-top:10px">
        <div class="line1"><b>🎁 هدية رصيد إضافية</b>
          <span class="muted" style="font-size:12.5px">تُضاف فوق الرصيد الحالي (${(u.balance_cents/100).toFixed(2)}$) ولا تستبدله.</span></div>
        <div class="line1">
          <input id="giftAmount-${id}" type="number" min="0.01" step="0.01" placeholder="مثال: 1.00" style="width:120px" title="قيمة الهدية بالدولار">
          <input id="giftNote-${id}" placeholder="ملاحظة اختيارية تظهر للمستخدم في الإشعار" style="flex:1;min-width:180px">
          <button class="act ok" onclick="sendGift(${id}, this)">🎁 إضافة كهدية</button>
        </div>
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
let _balanceBusy = false;
function currentBalanceCents(id){
  const u = (state.users||[]).find(x=>Number(x.telegram_id)===Number(id));
  return u ? Number(u.balance_cents||0) : 0;
}
async function setBalance(id, mode, btn){
  if(_balanceBusy) return;
  const amountInput = document.getElementById('balAmount-'+id);
  const reasonInput = document.getElementById('balReason-'+id);
  const reason = (reasonInput ? reasonInput.value : '').trim();
  const payload = {mode, reason};
  const current = currentBalanceCents(id);
  if(mode === 'clear'){
    if(!confirm('تصفير رصيد المستخدم بالكامل (الرصيد الحالي '+((current/100).toFixed(2))+'$)؟')) return;
  } else {
    const raw = amountInput ? amountInput.value.trim() : '';
    if(!raw) return toast('أدخل المبلغ بالدولار في الحقل الفارغ (مثال: 1.00)','err');
    const amount = parseFloat(raw);
    if(isNaN(amount) || amount <= 0) return toast('أدخل مبلغاً صحيحاً أكبر من صفر بالدولار (مثال: 1.00)','err');
    if(!reason) return toast('اكتب سبب العملية أولاً','err');
    const cents = Math.round(amount * 100);
    let message;
    if(mode === 'add'){
      message = 'إضافة '+amount.toFixed(2)+'$ فوق الرصيد الحالي '+(current/100).toFixed(2)+'$ ليصبح '+((current+cents)/100).toFixed(2)+'$؟';
    } else if(mode === 'subtract'){
      message = 'خصم '+amount.toFixed(2)+'$ من الرصيد الحالي '+(current/100).toFixed(2)+'$ ليصبح '+((current-cents)/100).toFixed(2)+'$؟';
    } else {
      message = 'تعيين الرصيد على '+amount.toFixed(2)+'$ بدلاً من '+(current/100).toFixed(2)+'$؟';
    }
    if(!confirm(message)) return;
    payload.amount = cents;
  }
  _balanceBusy = true;
  if(btn) btn.disabled = true;
  try{
    const r = await api('/api/users/'+id+'/balance',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    toast(r.notified ? 'تم تعديل الرصيد وإرسال إشعار للمستخدم ✓' : 'تم تعديل الرصيد', 'ok');
    lastRender.users = null; load();
  }catch(e){}
  finally{ _balanceBusy = false; if(btn) btn.disabled = false; }
}
let _giftBusy = false;
async function sendGift(id, btn){
  if(_giftBusy) return;
  let uid = id;
  let amountInput = id ? document.getElementById('giftAmount-'+id) : document.getElementById('giftAmount');
  let noteInput = id ? document.getElementById('giftNote-'+id) : document.getElementById('giftNote');
  if(!uid){
    const sel = document.getElementById('giftUser');
    uid = sel ? parseInt(sel.value,10) : 0;
  }
  if(!uid) return toast('اختر المستخدم أولاً','err');
  const raw = amountInput ? amountInput.value.trim() : '';
  if(!raw) return toast('أدخل قيمة الهدية بالدولار (مثال: 1.00)','err');
  const amount = parseFloat(raw);
  if(isNaN(amount) || amount <= 0) return toast('أدخل مبلغ هدية صحيحاً أكبر من صفر','err');
  if(amount > 10000) return toast('قيمة الهدية كبيرة جداً (الحد 10000$)','err');
  const note = (noteInput ? noteInput.value : '').trim();
  const cents = Math.round(amount * 100);
  const current = currentBalanceCents(uid);
  if(!confirm('إضافة '+amount.toFixed(2)+'$ كهدية فوق الرصيد الحالي '+(current/100).toFixed(2)+'$ ليصبح '+((current+cents)/100).toFixed(2)+'$؟')) return;
  _giftBusy = true;
  if(btn) btn.disabled = true;
  try{
    const r = await api('/api/users/'+uid+'/gift',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({amount_cents:cents, note})});
    toast('🎁 تمت إضافة '+r.amount_usd+'$ كهدية — الرصيد الجديد '+r.balance_usd+'$ — وأُرسل إشعار للمستخدم ✓','ok');
    if(amountInput) amountInput.value = '';
    if(noteInput) noteInput.value = '';
    lastRender.users = null; load();
  }catch(e){}
  finally{ _giftBusy = false; if(btn) btn.disabled = false; }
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
function categoryGenderLabel(g){ return g==='male'?'رجال فقط':(g==='female'?'نساء فقط':'للجميع'); }
function categoryPointsText(c){
  const pts = Number(c.points_min)===Number(c.points_max) ? String(c.points_min) : (c.points_min+'-'+c.points_max);
  const dollars = (Number(c.points_max)/POINTS_PER_DOLLAR).toFixed(2);
  return pts+' نقطة (حتى ≈ '+dollars+'$)';
}
async function renderCategories(){
  const res = await api('/api/categories');
  state.categories = res.items || [];
  const items = state.categories;
  let editingKey = state.catEditing;
  let draft = null;
  if(editingKey){
    const found = items.find(c=>c.key===editingKey);
    if(found) draft = Object.assign({}, found);
    else { state.catEditing = null; editingKey = null; }
  } else if(state.catDraft){
    draft = Object.assign({}, state.catDraft);
  }
  const isEdit = !!editingKey;
  const f = draft || {key:'', label_ar:'', label_en:'', icon:'📸', theme_key:'', theme_title:'', group_name:'',
    points_min:1, points_max:1, daily_limit:0, gender:'any', sort_order:999, active:1};
  const themesMap = {};
  items.forEach(c=>{
    const k = c.theme_key || c.group_name || 'general';
    if(!themesMap[k]) themesMap[k] = {key:k, title:c.theme_title || c.group_name || k, count:0};
    themesMap[k].count++;
  });
  const themes = Object.values(themesMap).sort((a,b)=>String(a.title).localeCompare(String(b.title),'ar'));
  const activeCount = items.filter(c=>c.active).length;
  const disabledCount = items.length - activeCount;
  const sorted = items.slice().sort((a,b)=>(Number(a.sort_order||0)-Number(b.sort_order||0)) || String(a.key).localeCompare(String(b.key)));
  const groups = {};
  sorted.forEach(c=>{
    const k = c.theme_key || c.group_name || 'general';
    (groups[k] = groups[k] || []).push(c);
  });
  const themeOptions = themes.map(t=>{
    const selected = (f.theme_key===t.key) ? ' selected' : '';
    return '<option value="'+esc(t.key)+'" data-title="'+esc(t.title)+'"'+selected+'>'+esc(t.title)+' ('+esc(t.key)+') — '+t.count+' نوع</option>';
  }).join('');
  const formHtml = '<div class="card cat-form" id="catForm">'
    +'<div class="row" style="justify-content:space-between">'
    +'<div><b style="font-size:15px">'+(isEdit?'✏️ تعديل النوع: '+esc(f.label_ar):'➕ إضافة نوع جديد')+'</b>'
    +'<div class="meta" style="margin-top:4px">'+(isEdit?'المفتاح الداخلي ثابت عند التعديل لأنه مرتبط بالمهام السابقة.':'المفتاح الداخلي معرّف ثابت (حروف إنجليزية صغيرة وأرقام و _) ولا يتغير بعد الحفظ.')+'</div></div>'
    +(isEdit||state.catDraft?'<button class="act ghost" onclick="resetCategoryForm()">نموذج فارغ</button>':'')
    +'</div>'
    +'<div class="form-grid">'
    +'<label class="field"><span>المفتاح الداخلي *</span><input id="catKey" value="'+esc(f.key)+'" placeholder="example_key" '+(isEdit?'readonly class="locked"':'')+'></label>'
    +'<label class="field"><span>الاسم بالعربية *</span><input id="catLabel" value="'+esc(f.label_ar)+'" placeholder="مثال: منظر طبيعي"></label>'
    +'<label class="field"><span>الاسم بالإنجليزية</span><input id="catLabelEn" value="'+esc(f.label_en)+'" placeholder="Nature view"></label>'
    +'<label class="field"><span>الأيقونة</span><input id="catIcon" value="'+esc(f.icon||'📸')+'" placeholder="📸"></label>'
    +'<label class="field"><span>اختر قسماً موجوداً</span><select id="catThemePick" onchange="pickCategoryTheme(this.value)"><option value="">— اختر لتعبئة حقول القسم —</option>'+themeOptions+'</select></label>'
    +'<label class="field"><span>مفتاح القسم *</span><input id="catThemeKey" value="'+esc(f.theme_key||'')+'" placeholder="nature"></label>'
    +'<label class="field"><span>اسم القسم الظاهر *</span><input id="catThemeTitle" value="'+esc(f.theme_title||'')+'" placeholder="طبيعة ومناظر"></label>'
    +'<label class="field"><span>أقل نقاط</span><input id="catMin" type="number" min="0" step="1" value="'+esc(f.points_min)+'"></label>'
    +'<label class="field"><span>أعلى نقاط</span><input id="catMax" type="number" min="0" step="1" value="'+esc(f.points_max)+'"></label>'
    +'<label class="field"><span>الحد اليومي (0 = بلا حد)</span><input id="catLimit" type="number" min="0" step="1" value="'+esc(f.daily_limit)+'"></label>'
    +'<label class="field"><span>الفئة المستهدفة</span><select id="catGender">'
      +'<option value="any"'+(f.gender==='any'||!f.gender?' selected':'')+'>للجميع</option>'
      +'<option value="male"'+(f.gender==='male'?' selected':'')+'>رجال فقط</option>'
      +'<option value="female"'+(f.gender==='female'?' selected':'')+'>نساء فقط</option>'
    +'</select></label>'
    +'<label class="field"><span>ترتيب العرض</span><input id="catSort" type="number" min="0" step="1" value="'+esc(f.sort_order==null?999:f.sort_order)+'"></label>'
    +'<label class="field"><span>الحالة</span><select id="catActive">'
      +'<option value="1"'+(f.active?' selected':'')+'>نشط — يظهر للمستخدمين</option>'
      +'<option value="0"'+(!f.active?' selected':'')+'>معطّل — يُخفى ويعرض رسالة غير متوفر</option>'
    +'</select></label>'
    +'</div>'
    +'<div class="row" style="margin-top:12px">'
    +'<button class="act ok" onclick="saveCategory()">'+(isEdit?'حفظ التعديلات':'إضافة النوع')+'</button>'
    +(isEdit?'<button class="act ghost" onclick="resetCategoryForm()">إلغاء التعديل</button>':'')
    +'</div>'
    +`<div class="meta" style="margin-top:10px">💡 عند تعطيل النوع يُخفى من القوائم، وإذا فتحه المستخدم من زر قديم تظهر له رسالة: «عذراً، هذا النوع غير متوفر حالياً.» — كل ${POINTS_PER_DOLLAR} نقطة = 1$.</div>`
    +'</div>';
  const cardsHtml = Object.keys(groups).map(themeKey=>{
    const list = groups[themeKey];
    const title = list[0].theme_title || list[0].group_name || themeKey;
    const cards = list.map(c=>{
      const badge = c.active ? '<span class="badge ok">نشط</span>' : '<span class="badge danger">معطّل</span>';
      const pts = categoryPointsText(c);
      const limit = c.daily_limit ? ('يومي: '+c.daily_limit) : 'يومي: بلا حد';
      const tasks = c.task_count ? (' · مهام مرتبطة: '+c.task_count) : '';
      const safeKey = String(c.key).replace(/\\/g,'\\\\').replace(/'/g,"\\'");
      return '<div class="card '+(c.active?'':'cat-off')+'">'
        +'<div class="meta">'+esc(c.icon||'📸')+' <b style="color:var(--text);font-size:14.5px">'+esc(c.label_ar)+'</b>'
        +' <span class="muted">/ '+esc(c.label_en)+'</span> <code>'+esc(c.key)+'</code> '+badge+'</div>'
        +'<div class="desc">'+esc(pts)+' · '+esc(categoryGenderLabel(c.gender))+' · '+esc(limit)+' · الترتيب: '+esc(c.sort_order==null?'—':c.sort_order)+esc(tasks)+'</div>'
        +'<div class="row">'
        +'<button class="act" onclick="editCategory(\''+safeKey+'\')">✏️ تعديل</button>'
        +'<button class="act ghost" onclick="cloneCategory(\''+safeKey+'\')">📋 نسخ كنوع جديد</button>'
        +'<button class="act '+(c.active?'warn':'ok')+'" onclick="toggleCategory(\''+safeKey+'\','+(c.active?0:1)+')">'+(c.active?'⏸️ تعطيل':'▶️ تفعيل')+'</button>'
        +'<button class="act danger" onclick="deleteCategory(\''+safeKey+'\')">🗑️ حذف</button>'
        +'</div></div>';
    }).join('');
    return '<div class="cat-section"><div class="cat-sec-head"><b>'+esc(title)+'</b> <code>'+esc(themeKey)+'</code> <span class="badge">'+list.length+' نوع</span></div><div class="grid">'+cards+'</div></div>';
  }).join('');
  $('categories').innerHTML = '<div class="card"><div class="row" style="justify-content:space-between">'
    +'<div><b style="font-size:15px">إدارة أنواع الصور والأقسام</b>'
    +'<div class="meta">إجمالي الأنواع: <b>'+items.length+'</b> · نشطة: <b>'+activeCount+'</b> · معطّلة: <b>'+disabledCount+'</b> · الأقسام: <b>'+themes.length+'</b></div></div>'
    +'<button class="act ghost" onclick="resetCategoryForm()">➕ إضافة نوع جديد</button>'
    +'</div></div>'
    +formHtml
    +(cardsHtml || '<div class="empty">لا توجد أنواع بعد. أضف أول نوع من النموذج أعلاه.</div>');
}
function pickCategoryTheme(key){
  if(!key) return;
  const cat = (state.categories||[]).find(c=>(c.theme_key||c.group_name||'general')===key);
  if(!cat) return;
  const keyEl = $('catThemeKey'); const titleEl = $('catThemeTitle');
  if(keyEl) keyEl.value = key;
  if(titleEl) titleEl.value = cat.theme_title || cat.group_name || key;
}
function resetCategoryForm(){
  state.catEditing = null; state.catDraft = null;
  lastRender.categories = null;
  load().then(()=>{ const el=$('catForm'); if(el) el.scrollIntoView({behavior:'smooth',block:'start'}); });
}
function editCategory(key){
  const cat = (state.categories||[]).find(c=>c.key===key);
  if(!cat) return;
  state.catEditing = key; state.catDraft = null; lastRender.categories = null;
  load().then(()=>{ const el=$('catForm'); if(el) el.scrollIntoView({behavior:'smooth',block:'start'}); const first=$('catLabel'); if(first) first.focus(); });
}
function cloneCategory(key){
  const cat = (state.categories||[]).find(c=>c.key===key);
  if(!cat) return;
  state.catEditing = null;
  state.catDraft = Object.assign({}, cat, {key:'', label_ar:cat.label_ar+' (نسخة)', active:1, sort_order:999});
  lastRender.categories = null;
  load().then(()=>{ const el=$('catForm'); if(el) el.scrollIntoView({behavior:'smooth',block:'start'}); const first=$('catKey'); if(first) first.focus(); });
}
async function saveCategory(){
  const isEdit = !!state.catEditing;
  const key = isEdit ? state.catEditing : ($('catKey').value||'').trim().toLowerCase().replace(/\s+/g,'_');
  const labelAr = ($('catLabel').value||'').trim();
  const labelEn = ($('catLabelEn').value||'').trim();
  const icon = ($('catIcon').value||'📸').trim() || '📸';
  const themeKey = ($('catThemeKey').value||'').trim().toLowerCase().replace(/\s+/g,'_');
  const themeTitle = ($('catThemeTitle').value||'').trim();
  const min = parseInt($('catMin').value||'0',10);
  const max = parseInt($('catMax').value||'0',10);
  const limit = parseInt($('catLimit').value||'0',10);
  const sort = parseInt($('catSort').value||'999',10);
  const gender = $('catGender').value || 'any';
  const active = ($('catActive').value||'1') === '1';
  if(!key || !labelAr) return toast('المفتاح الداخلي والاسم بالعربية مطلوبان','err');
  if(!/^[a-z0-9_]{2,40}$/.test(key)) return toast('المفتاح: حروف إنجليزية صغيرة وأرقام و _ فقط (2-40)','err');
  if(!themeKey || !themeTitle) return toast('حدد القسم (المفتاح والاسم الظاهر) أولاً','err');
  if(isNaN(min) || min<0 || isNaN(max) || max<0) return toast('أدخل نقاطاً صحيحة غير سالبة','err');
  if(max<min) return toast('أعلى نقاط يجب أن يكون أكبر من أو يساوي أقل نقاط','err');
  if(isNaN(limit) || limit<0) return toast('الحد اليومي غير صالح','err');
  if(isNaN(sort) || sort<0) return toast('ترتيب العرض غير صالح','err');
  const body = {key, label_ar:labelAr, label_en:labelEn || labelAr, icon, group_name:themeTitle,
    theme_key:themeKey, theme_title:themeTitle, points_min:min, points_max:max, daily_limit:limit,
    gender, sort_order:sort, active, create_only:!isEdit};
  try{
    await api('/api/categories',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    toast(isEdit ? 'تم حفظ تعديلات النوع ✓' : 'تمت إضافة النوع ✓','ok');
    state.catEditing = null; state.catDraft = null; lastRender.categories = null;
    load();
  }catch(e){}
}
async function toggleCategory(key, active){
  if(!active && !confirm('تعطيل النوع «'+key+'»؟ سيختفي عن المستخدمين وتظهر لهم رسالة أنه غير متوفر حالياً.')) return;
  try{
    await api(`/api/categories/${encodeURIComponent(key)}?active=${active}`,{method:'PATCH'});
    toast(active ? 'تم تفعيل النوع ✓' : 'تم تعطيل النوع — سيظهر للمستخدم أنه غير متوفر حالياً','ok');
    lastRender.categories = null; load();
  }catch(e){}
}
async function deleteCategory(key){
  const cat = (state.categories||[]).find(c=>c.key===key);
  if(cat && cat.task_count){
    toast('لا يمكن حذف نوع مرتبط بـ '+cat.task_count+' مهمة — عطّله بدلاً من ذلك','err');
    return;
  }
  if(!confirm('حذف النوع «'+key+'» نهائياً؟ (التعطيل أفضل إذا كان مستخدماً سابقاً)')) return;
  try{
    await api(`/api/categories/${encodeURIComponent(key)}`,{method:'DELETE'});
    toast('تم حذف النوع','ok');
    if(state.catEditing===key){ state.catEditing=null; state.catDraft=null; }
    lastRender.categories = null; load();
  }catch(e){}
}

/* ------------------------------------------------------------ مركز القيادة */
/* ------------------------------------------------------------ المحادثات */
const KIND_LABELS = {text:'نص',photo:'صورة',video:'فيديو',document:'ملف',voice:'رسالة صوتية',audio:'صوت',sticker:'ملصق',animation:'صورة متحركة',video_note:'فيديو دائري',location:'موقع',contact:'جهة اتصال',poll:'استطلاع',button:'زر',other:'أخرى',reply:'رد مباشر',balance:'رصيد',withdrawal:'سحب',task:'مهمة',broadcast:'إشعار جماعي',direct:'إشعار',manual:'إشعار',referral:'إحالة',gift:'هدية'};
function kindLabel(k){ return KIND_LABELS[k]||k||'—'; }
function fmtTime(s){
  if(!s) return '';
  try{ return new Date(s).toLocaleString('ar-EG',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}); }
  catch(e){ return s; }
}
function fmtBytes(n){
  n=Number(n||0); if(!n) return '';
  if(n<1024) return n+' B';
  if(n<1024*1024) return (n/1024).toFixed(1)+' KB';
  return (n/1024/1024).toFixed(1)+' MB';
}
function outStatus(m){
  if(m.status==='queued') return '<span class="badge warn">⏳ قيد الإرسال</span>';
  if(m.status==='failed') return '<span class="badge danger" title="'+esc(m.error||'')+'">✗ لم تصل</span>'+(m.error?'<div class="meta" style="color:#fca5a5;margin:4px 0 0">'+esc(m.error)+'</div>':'');
  if(m.seen_at) return '<span class="badge ok" title="'+esc(fmtTime(m.seen_at))+'">👁 شوهدت</span>';
  return '<span class="badge info" title="يُعلَم عند أول نشاط لاحق للمستخدم">✓ وصلت — لم يُشاهد بعد</span>';
}
function mediaHtml(m){
  if(!m.media_path){
    if(!m.media_type) return '';
    return '<div class="meta">📎 '+kindLabel(m.media_type)+(m.file_name?' — '+esc(m.file_name):'')+(m.file_size?' ('+fmtBytes(m.file_size)+')':'')+'</div>';
  }
  const clean=String(m.media_path).replace(/\\/g,'/').replace(/^\/+/,'');
  const url='/media/'+clean.split('/').map(encodeURIComponent).join('/');
  const isImage=['photo','sticker','animation','video_note'].includes(m.media_type) || /\.(png|jpe?g|webp|gif)$/i.test(clean);
  if(isImage) return '<a href="'+url+'" target="_blank"><img src="'+url+'" style="max-width:240px;max-height:220px;border-radius:10px;display:block;margin:6px 0" loading="lazy"></a>';
  return '<a class="act ghost" href="'+url+'" target="_blank">📎 '+esc(m.file_name||kindLabel(m.media_type))+'</a>';
}
function bubbleHtml(m){
  const inb = m.direction==='in';
  const text = (m.text||'').trim();
  const caption = (m.caption||'').trim();
  const quoteLine = m.reply_to_ref ? '<div class="meta">↩️ رداً على رسالة سابقة</div>' : '';
  const body = inb
    ? mediaHtml(m)+(text?'<div class="desc">'+esc(text)+'</div>':'')+(caption && caption!==text?'<div class="meta">'+esc(caption)+'</div>':'')
    : '<div class="meta"><span class="badge info">'+esc(kindLabel(m.kind))+'</span></div><div class="desc">'+esc(text)+'</div>';
  const status = inb
    ? '<span class="badge '+(m.status==='unread'?'warn':'')+'">'+(m.status==='unread'?'جديدة (غير مقروءة)':'مقروءة')+'</span>'
    : outStatus(m);
  const preview = encodeURIComponent(((text||caption||kindLabel(m.kind))||'').slice(0,70));
  const quoteBtn = inb && m.telegram_message_id
    ? '<button class="act ghost" style="padding:4px 10px;font-size:12px" onclick="setReplyTo(\''+esc(m.id)+'\',\''+preview+'\')">رد على هذه الرسالة</button>'
    : '';
  return '<div class="bubble '+(inb?'in':'out')+'" data-id="'+esc(m.id)+'">'
    +'<div class="bubble-head"><span>'+(inb?'👤 المستخدم':'🤖 البوت')+'</span><span class="meta" style="margin:0">'+esc(fmtTime(m.created_at))+'</span></div>'
    +quoteLine+body
    +'<div class="bubble-foot">'+status+' '+quoteBtn+'</div></div>';
}
function profileHtml(p){
  const row=(k,v)=>'<div class="kv"><span>'+k+'</span><b>'+v+'</b></div>';
  return '<div class="profile-grid">'
    +row('المعرّف','<code>'+esc(p.telegram_id)+'</code>')
    +row('الاسم',esc(p.full_name||p.username||'—'))
    +row('اسم المستخدم',p.username?'@'+esc(p.username):'—')
    +row('اللغة',p.language==='en'?'English':'العربية')
    +row('الرصيد','<b>'+((p.balance_cents||0)/100).toFixed(2)+'$</b>')
    +row('النقاط',String(p.points||0))
    +row('المهام','مقبولة '+(p.tasks_accepted||0)+' · مرفوضة '+(p.tasks_rejected||0)+' · معلّقة '+(p.tasks_pending||0))
    +row('المحفظة',esc(p.wallet_type||'—'))
    +(p.wallet_address?row('عنوان المحفظة','<code>'+esc(p.wallet_address)+'</code>'):'')
    +row('الإحالات',String(p.referral_count||0)+(p.referred_by?' (بدعوة '+esc(p.referred_by)+')':''))
    +row('السحوبات',(p.withdrawal_requests||0)+' طلب · '+((p.withdrawn_cents||0)/100).toFixed(2)+'$')
    +row('الجنس',p.gender==='female'?'أنثى':(p.gender==='male'?'ذكر':'—'))
    +row('أنشئ في',esc(fmtTime(p.created_at)))
    +row('آخر نشاط',esc(fmtTime(p.last_seen_at)||'—'))
    +row('الموافقة على الشروط',p.consent_at?esc(fmtTime(p.consent_at)):'لم يكتمل')
    +row('موافقة الصور',p.image_consent_at?esc(fmtTime(p.image_consent_at)):'—')
    +row('الحالة',p.banned?'<span class="badge danger">محظور</span>':(p.blocked_bot?'<span class="badge warn">تعذّر الوصول إليه</span>'+(p.blocked_reason?' — <code>'+esc(p.blocked_reason)+'</code>':''):'<span class="badge ok">نشط</span>'))
    +row('الرسائل الواردة',(p.messages_total||0)+' · غير مقروءة '+(p.unread_count||0))
    +row('الإشعارات','وصلت '+(p.notifications_sent||0)+' · فشلت '+(p.notifications_failed||0)+' · شوهدت '+(p.notifications_seen||0)+' · بانتظار '+(p.notifications_queued||0))
    +'</div>';
}
let _chatReadInFlight = false;
async function renderChats(){
  await loadReferralInfo();
  const search = state.chatSearch ? '?q='+encodeURIComponent(state.chatSearch) : '';
  const data = await api('/api/conversations'+search);
  const selected = state.chatUser;
  let detail = null;
  if(selected) detail = await api('/api/conversations/'+selected);
  const sig = JSON.stringify([search, selected, (state.referralInfo||{}).link_prefix||'', data.items.map(c=>[c.telegram_id,c.unread_count,c.last_in_at,c.last_out_at,c.failed_notifications,c.last_in_text,c.last_out_text,c.blocked_bot]), detail?[detail.profile.referral_link?detail.profile.referral_link.code:'', detail.profile.referral_link?detail.profile.referral_link.reward_cents:0, detail.timeline.map(m=>[m.id,m.status,m.seen_at,m.error])]:null]);
  if(!changed('chats',sig)) return;
  if(selected && detail && detail.stats.unread_count>0 && !_chatReadInFlight){
    _chatReadInFlight=true;
    api('/api/conversations/'+selected+'/read',{method:'POST'})
      .then(()=>{ _chatReadInFlight=false; lastRender.chats=null; load().catch(()=>{}); })
      .catch(()=>{ _chatReadInFlight=false; });
  }
  const list = data.items.length ? data.items.map(c=>{
    const active = c.telegram_id===selected;
    const last = c.last_in_text || c.last_out_text || 'لا توجد رسائل';
    const preview = (c.last_in_at && (!c.last_out_at || c.last_in_at>=c.last_out_at)) ? last : '↩ '+last;
    return '<div class="chat-item '+(active?'active':'')+'" onclick="openChat('+c.telegram_id+')">'
      +'<div class="row" style="justify-content:space-between;gap:6px"><b style="font-size:13.5px">'+esc(c.full_name||c.username||('مستخدم '+c.telegram_id))+'</b>'
      +'<span class="meta" style="margin:0">'+esc(fmtTime(c.last_in_at||c.last_out_at))+'</span></div>'
      +'<div class="meta" style="margin:4px 0"><code>'+esc(c.telegram_id)+'</code>'+(c.username?' @'+esc(c.username):'')+'</div>'
      +'<div class="desc" style="font-size:12.5px;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%">'+esc(preview)+'</div>'
      +'<div class="row" style="margin-top:6px;gap:5px">'
      +(c.unread_count?'<span class="badge danger">'+c.unread_count+' جديدة</span>':'')
      +(c.failed_notifications?'<span class="badge danger">'+c.failed_notifications+' فشل</span>':'')
      +(c.blocked_bot?'<span class="badge warn">لم تصل</span>':'')
      +'</div></div>';
  }).join('') : '<div class="empty">لا توجد محادثات بعد. ستظهر هنا رسائل المستخدمين للبوت تلقائياً.</div>';
  let chatPanel = '<div class="chat-panel"><div class="empty">اختر مستخدماً من القائمة لعرض محادثته وكامل تفاصيله.</div></div>';
  if(detail){
    const p = detail.profile;
    const timeline = detail.timeline.length ? detail.timeline.map(bubbleHtml).join('') : '<div class="empty">لا توجد رسائل بعد.</div>';
    const quote = state.replyTo ? '<div class="reply-quote"><span>↩️ رداً على: '+esc(state.replyTo.preview)+'</span><button class="act ghost" style="padding:4px 10px" onclick="clearReplyTo()">إلغاء الاقتباس</button></div>' : '';
    chatPanel = '<div class="chat-panel">'
      +'<div class="chat-head"><div><b style="font-size:16px">'+esc(p.full_name||p.username||('مستخدم '+p.telegram_id))+'</b>'
      +'<div class="meta">'+(p.username?'@'+esc(p.username)+' · ':'')+'<code>'+esc(p.telegram_id)+'</code>'
      +(p.blocked_bot?' <span class="badge warn" title="'+esc(p.blocked_reason||'')+'">تعذّر الوصول إليه'+(p.blocked_reason?' — '+esc(p.blocked_reason):'')+'</span>':'')
      +(p.banned?' <span class="badge danger">محظور</span>':'')+'</div></div>'
      +'<div class="row"><button class="act ghost" onclick="markChatRead('+p.telegram_id+')">تحديد كمقروء</button>'
      +'<button class="act ghost" onclick="openUser('+p.telegram_id+')">تفاصيل الملف</button></div></div>'
      +'<details class="profile-box" open><summary>كافة تفاصيل المستخدم</summary>'+profileHtml(p)+'</details>'
      +refBoxHtml(p, 'chat')
      +'<div class="chat-timeline" id="chatTimeline">'+timeline+'</div>'
      +'<div class="chat-compose">'+quote
      +'<textarea id="replyText" rows="3" placeholder="اكتب رسالة للمستخدم عبر البوت... (يمكنك الرد على أي رسالة بضغط زر «رد على هذه الرسالة»)"></textarea>'
      +'<div class="row" style="justify-content:space-between;margin-top:8px">'
      +'<span class="muted" style="font-size:12px">الحالة: ⏳ قيد الإرسال · ✓ وصلت · 👁 شوهدت عند أول نشاط لاحق · ✗ لم تصل</span>'
      +'<button class="act" onclick="sendChatReply('+p.telegram_id+')">إرسال للمستخدم</button></div></div></div>';
  }
  $('chats').innerHTML = '<div class="chat-toolbar">'
    +'<input id="chatSearch" placeholder="بحث بالاسم أو المعرّف أو محتوى الرسالة" value="'+esc(state.chatSearch)+'" oninput="state.chatSearch=this.value" onkeyup="if(event.key===\'Enter\')load()">'
    +'<button class="act ghost" onclick="load()">بحث</button>'
    +(data.unread_total?'<span class="badge danger">إجمالي غير المقروء: '+data.unread_total+'</span>':'')
    +'</div><div class="chat-layout"><div class="chat-list">'+list+'</div>'+chatPanel+'</div>';
  const tl = $('chatTimeline');
  if(tl) tl.scrollTop = tl.scrollHeight;
}
function openChat(id){
  state.chatUser=id; state.replyTo=null; state.tab='chats'; lastRender.chats=null;
  document.querySelectorAll('#tabs button').forEach(x=>x.classList.toggle('active', x.dataset.tab==='chats'));
  document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('hidden', t.id!=='chats'));
  load().catch(()=>{});
}
async function markChatRead(id){
  try{ await api('/api/conversations/'+id+'/read',{method:'POST'}); lastRender.chats=null; load(); }catch(e){}
}
function setReplyTo(ref, preview){
  state.replyTo={ref, preview: decodeURIComponent(preview)};
  lastRender.chats=null;
  load().then(()=>{ const el=$('replyText'); if(el) el.focus(); });
}
function clearReplyTo(){ state.replyTo=null; lastRender.chats=null; load(); }
async function sendChatReply(id){
  const el=$('replyText'); const text=(el?el.value:'').trim();
  if(!text) return toast('اكتب نص الرد أولاً','err');
  const body={text};
  if(state.replyTo && state.replyTo.ref) body.reply_to_ref=state.replyTo.ref;
  try{
    await api('/api/conversations/'+id+'/reply',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    state.replyTo=null; toast('تمت جدولة الرد — ستظهر حالته بعد إرساله','ok');
    lastRender.chats=null; load();
  }catch(e){}
}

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
        <div style="font-weight:700;margin-bottom:8px">إرسال إشعار / تنبيه للمستخدمين</div>
        <div class="meta">يُرسل عبر طابور أوامر البوت (فردي أو جماعي). اترك المعرّفات فارغة للإرسال لكل غير المحظورين.</div>
        <div class="row" style="margin:8px 0">
          <button class="act ghost" type="button" onclick="setTemplate('🎉 عرض جديد! رصيدك ينتظرك — افتح البوت الآن.')">🎉 عرض</button>
          <button class="act ghost" type="button" onclick="setTemplate('⚠️ تنبيه: أرسل 3 صور على الأقل اليوم لتجنّب الخصم.')">⚠️ تنبيه</button>
          <button class="act ghost" type="button" onclick="setTemplate('✅ تمت مراجعة مهمتك، تفقّد رصيدك الآن.')">✅ تحديث</button>
        </div>
        <textarea id="bcText" rows="4" style="width:100%;margin-top:4px" placeholder="نص الإشعار: عروض، مكافآت، خصومات، تحديثات..."></textarea>
        <input id="bcIds" style="width:100%;margin-top:8px" placeholder="معرّفات المستخدمين مفصولة بفواصل (اختياري) مثال: 123,456">
        <div class="row" style="margin-top:8px">
          <button class="act" onclick="sendBroadcast()">إرسال الإشعار</button>
          <span class="muted">سيُسجَّل في سجل العمليات ويُرسل خلال ثوانٍ.</span>
        </div>
      </div>
    </div>
    <div class="grid">
      <div class="card">
        <div style="font-weight:700;margin-bottom:8px">💾 الحفظ الدائم والنسخ الاحتياطي</div>
        <div class="backup-box">
          <div class="kv"><span>الوجهات المهيّأة</span><b>${esc((backup.targets_configured||[]).map(x=>x==='github'?'GitHub':'Telegram').join(' + ')||'غير مهيّأة')}</b></div>
          <div class="kv"><span>آخر نسخة</span><b>${backup.last_backup&&backup.last_backup.at?esc(backup.last_backup.at):'لم تُنشأ بعد'}</b></div>
          <div class="kv"><span>حالة آخر نسخة</span><b>${backup.last_backup&&backup.last_backup.ok?'✅ ناجحة':(backup.last_backup&&backup.last_backup.at?'⚠️ فشلت':'—')}</b></div>
          <div class="kv"><span>الصفوف المحفوظة</span><b>${esc(Object.entries(backup.row_counts||{}).map(([k,v])=>k+':'+v).join(' · '))}</b></div>
          <div class="kv"><span>تخزين الصور الآمن</span><b>${backup.media&&backup.media.configured?'✅ مشفّر على GitHub ('+esc(backup.media.branch)+')':'غير مهيّأ'}</b></div>
          <div class="kv"><span>ملفات رُفعت هذه الجلسة</span><b>${backup.media?(backup.media.uploaded_this_session||0):0}</b></div>
        </div>
        ${backup.last_backup&&backup.last_backup.error?'<div class="toast err" style="position:static;animation:none">'+esc(backup.last_backup.error)+'</div>':''}
        <div class="row" style="margin-top:10px">
          <button class="act" onclick="runBackup()">إنشاء نسخة الآن</button>
          <button class="act warn" onclick="restoreBackup()">استعادة الأحدث</button>
          <button class="act ghost" onclick="syncMedia(this)">☁️ مزامنة الصور الآن</button>
        </div>
        <div class="meta" style="margin-top:8px">النسخ مشفّرة AES-GCM وتُحفظ تلقائياً كل ساعة وعند كل تعديل حساس، وتُستعاد تلقائياً عند بدء الخدمة.</div>
      </div>
      <div class="card">
        <div style="font-weight:700;margin-bottom:8px">حالة الاتصال والأمان</div>
        <div class="backup-box">
          <div class="kv"><span>قاعدة البيانات</span><b><code>${esc(sys.db_path||'')}</code></b></div>
          <div class="kv"><span>حجم الملف</span><b>${Math.round((backup.db_bytes||0)/1024)} KB</b></div>
          <div class="kv"><span>آخر فحص</span><b>${esc((sys.time||'').slice(11,19))}</b></div>
        </div>
        <div class="meta" style="margin-top:8px">كلمة المرور محفوظة في كوكي HttpOnly ولا تظهر في الروابط. الرابط المخصص للهاتف: <code>/panel</code></div>
      </div>
    </div>
`;
}

function setTemplate(text){ const el=$('bcText'); if(el){ el.value=text; el.focus(); } }
async function runBackup(){
  try{
    const r = await api('/api/backup/run',{method:'POST'});
    toast(r.ok ? 'تم حفظ نسخة مشفّرة في: '+(r.targets||[]).join(', ') : 'فشل النسخ: '+(r.error||''), r.ok?'ok':'err');
    load();
  }catch(e){}
}
async function restoreBackup(){
  if(!confirm('سيتم استبدال البيانات الحالية بأحدث نسخة مشفّرة متاحة. هل أنت متأكد؟')) return;
  try{
    const r = await api('/api/backup/restore',{method:'POST'});
    toast(r.restored ? 'تمت الاستعادة من '+r.source : 'لم تُستعد: '+(r.reason||''), r.ok?'ok':'err');
    load();
  }catch(e){}
}
async function syncMedia(btn){
  if(btn){ btn.disabled=true; btn.textContent='جارٍ رفع الصور...'; }
  try{
    const r = await api('/api/media/sync',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});
    toast('مزامنة الصور: رُفع '+r.uploaded+' — فشل '+r.failed+' — تُخطّي '+r.skipped, r.failed?'err':'ok');
    lastRender.commandCenter=null; load();
  }catch(e){}
  if(btn){ btn.disabled=false; btn.textContent='☁️ مزامنة الصور الآن'; }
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
    data["media"] = media_storage.status()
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


@app.post("/api/inspect")
def request_inspect(body: dict) -> dict:
    """طلب فحص قراءة فقط داخل جلسة Pyrogram العاملة على Render (دون فتح جلسة ثانية)."""
    op = str(body.get("op", ""))
    if op not in ("dialogs", "history", "chat", "send"):
        raise HTTPException(status_code=400, detail="عملية الفحص غير مدعومة")
    payload = {"op": op}
    if "chat_id" in body:
        payload["chat_id"] = body["chat_id"]
    if "limit" in body:
        payload["limit"] = body["limit"]
    if op == "send":
        text = str(body.get("text", "")).strip()
        if not text:
            raise HTTPException(status_code=400, detail="نص الرسالة مطلوب")
        payload["text"] = text[:4000]
        if "wait" in body:
            payload["wait"] = max(0, min(int(body["wait"]), 20))
    command_id = store.add_command(None, "user", "inspect", payload)
    return {"ok": True, "id": command_id, "status": "pending"}


@app.get("/api/inspect/{command_id}")
def inspect_result(command_id: int) -> dict:
    row = store.get_command(command_id)
    if not row or row["action"] != "inspect":
        raise HTTPException(status_code=404, detail="طلب الفحص غير موجود")
    path = INSPECT_DIR / f"{command_id}.json"
    data = None
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
    return {
        "id": command_id,
        "status": row["status"],
        "result": row.get("result"),
        "data": data,
    }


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
                "full_name": item.get("full_name") or "",
                "username": item.get("username") or "",
                "language": item.get("language") or "",
                "last_seen_at": item.get("last_seen_at") or "",
                "blocked_bot": item.get("blocked_bot") or 0,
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
            "full_name",
            "username",
            "language",
            "last_seen_at",
            "blocked_bot",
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


def _queue_notify(
    user_id: int,
    text: str,
    kind: str = "manual",
    reply_to_message_id: int | None = None,
    reply_to_ref: str = "",
) -> tuple[int, int]:
    """ينشئ إشعاراً قابلاً لتتبّع التسليم والمشاهدة ويدرجه في طابور أوامر البوت."""
    notification_id = store.create_notification(
        user_id, kind, text, reply_to_message_id=reply_to_message_id, reply_to_ref=reply_to_ref
    )
    payload = {
        "user_id": int(user_id),
        "text": text,
        "notification_id": notification_id,
    }
    if reply_to_message_id:
        payload["reply_to_message_id"] = int(reply_to_message_id)
    command_id = store.add_command(None, "bot", "notify", payload)
    store.link_notification_command(notification_id, command_id)
    return notification_id, command_id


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
    kind = "direct" if len(targets) == 1 else "broadcast"
    for uid in targets[:5000]:
        _queue_notify(uid, text, kind=kind)
        sent += 1
    store.add_admin_action("إشعار جماعي", f"{sent} مستخدم", text[:200])
    return {"ok": True, "sent": sent}


@app.get("/api/conversations")
def conversations(q: str = "", limit: int = Query(200, ge=1, le=500)) -> dict:
    """قائمة محادثات المستخدمين مع ملخّصات غير المقروء والفاشل."""
    items = store.conversation_list(limit=limit, query=q)
    for item in items:
        stats = store.conversation_stats(int(item["telegram_id"]))
        item.update(stats)
    return {
        "items": items,
        "unread_total": sum(int(item.get("unread_count") or 0) for item in items),
    }


@app.get("/api/conversations/{telegram_id}")
def conversation_detail(telegram_id: int, limit: int = Query(300, ge=1, le=1000)) -> dict:
    """تفاصيل المستخدم الكاملة + خط زمني موحّد للرسائل الواردة والصادرة."""
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    stats = store.conversation_stats(telegram_id)
    timeline = store.conversation_timeline(telegram_id, limit=limit)
    summary = store.user_task_summary(telegram_id)
    totals = store.withdrawal_totals_by_user().get(telegram_id, {})
    profile = {
        **user,
        **stats,
        "points": store.user_points_total(telegram_id),
        "tasks_accepted": summary.get("accepted", 0),
        "tasks_rejected": summary.get("rejected", 0),
        "tasks_pending": summary.get("pending", 0),
        "withdrawal_requests": totals.get("requests", 0),
        "withdrawn_cents": totals.get("total_cents", 0),
        "referral_link": store.get_active_referral_link(telegram_id),
    }
    return {"user": profile, "profile": profile, "stats": stats, "timeline": timeline}


@app.post("/api/conversations/{telegram_id}/reply")
def conversation_reply(telegram_id: int, body: dict) -> dict:
    """إرسال رد مباشر للمستخدم عبر البوت (اختيارياً كرد على رسالة محددة)."""
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    text = str(body.get("text", "")).strip()
    if not text:
        raise HTTPException(status_code=400, detail="نص الرد مطلوب")
    if len(text) > 4000:
        raise HTTPException(status_code=400, detail="نص الرد طويل جداً")
    reply_to_ref = str(body.get("reply_to_ref") or "").strip()
    reply_to_message_id = body.get("reply_to_message_id")
    if reply_to_message_id in (None, ""):
        reply_to_message_id = None
        if reply_to_ref:
            original = store.get_message(reply_to_ref)
            if original and str(original.get("message_ref") or "").isdigit():
                reply_to_message_id = int(original["message_ref"])
            elif reply_to_ref.isdigit():
                reply_to_message_id = int(reply_to_ref)
    else:
        try:
            reply_to_message_id = int(reply_to_message_id)
        except (TypeError, ValueError):
            reply_to_message_id = None
    notification_id, command_id = _queue_notify(
        telegram_id,
        text,
        kind="reply",
        reply_to_message_id=reply_to_message_id,
        reply_to_ref=reply_to_ref,
    )
    store.add_admin_action(
        "رد مباشر",
        str(telegram_id),
        (f"رداً على {reply_to_ref[:8]} — " if reply_to_ref else "") + text[:200],
    )
    return {
        "ok": True,
        "notification_id": notification_id,
        "command_id": command_id,
        "reply_to_message_id": reply_to_message_id,
    }


@app.post("/api/conversations/{telegram_id}/read")
def conversation_read(telegram_id: int) -> dict:
    """تحديد رسائل المستخدم الواردة كمقروءة داخلياً — دون إشعار المستخدم إطلاقاً."""
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    marked = store.mark_conversation_read(telegram_id)
    return {"ok": True, "marked": marked}


@app.get("/api/notifications")
def notifications(
    user_id: int | None = None,
    status: str | None = None,
    limit: int = Query(200, ge=1, le=1000),
) -> dict:
    """سجل الإشعارات الصادرة مع حالة التسليم والفشل والمشاهدة."""
    items = store.list_notifications(limit=limit, user_id=user_id, status=status or None)
    return {"items": items}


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
    _queue_notify(task["user_id"], text, kind="task")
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
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    tasks = store.list_user_tasks(telegram_id, limit=100)
    for item in tasks:
        path = item.get("file_path")
        if not path and item.get("stock_id"):
            stock = store.get_stock(item["stock_id"])
            path = stock["file_path"] if stock else None
        item["image_path"] = _media_url(path)
    summary = store.user_task_summary(telegram_id)
    totals = store.withdrawal_totals_by_user().get(telegram_id, {})
    profile = {
        **user,
        **store.conversation_stats(telegram_id),
        "points": store.user_points_total(telegram_id),
        "tasks_accepted": summary.get("accepted", 0),
        "tasks_rejected": summary.get("rejected", 0),
        "tasks_pending": summary.get("pending", 0),
        "withdrawal_requests": totals.get("requests", 0),
        "withdrawn_cents": totals.get("total_cents", 0),
        "referral_link": store.get_active_referral_link(telegram_id),
    }
    return {
        "user": user,
        "profile": profile,
        "points": store.user_points_total(telegram_id),
        "tasks": tasks,
        "withdrawals": store.list_withdrawals(user_id=telegram_id, limit=100),
        "logs": store.balance_logs(telegram_id, limit=100),
        "summary": summary,
    }


@app.get("/api/users/{telegram_id}/ledger")
def user_ledger(telegram_id: int, limit: int = Query(1000, ge=1, le=5000)) -> dict:
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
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
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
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
        _queue_notify(telegram_id, text, kind="balance")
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
    try:
        await asyncio.to_thread(media_storage.backup_file, target)
    except Exception:
        pass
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
    links = store.active_referral_links_map()
    items = store.list_users(limit=5000)
    for item in items:
        summary = totals.get(item["telegram_id"], {})
        item["withdrawal_requests"] = summary.get("requests", 0)
        item["withdrawn_cents"] = summary.get("total_cents", 0)
        item["referral_link"] = links.get(int(item["telegram_id"]))
    return {"items": items}


_bot_username_cache: str = ""


def _get_bot_username() -> str:
    """اسم مستخدم البوت لواجهة روابط الإحالة (يُفضّل الإعداد ثم getMe مرة واحدة)."""
    global _bot_username_cache
    if _bot_username_cache:
        return _bot_username_cache
    if BOT_USERNAME:
        _bot_username_cache = BOT_USERNAME
        return _bot_username_cache
    if not BOT_TOKEN:
        return ""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getMe"
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        return ""
    username = str((data.get("result") or {}).get("username") or "") if data.get("ok") else ""
    if username:
        _bot_username_cache = username
    return username


def _referral_url(code: str) -> str:
    username = _get_bot_username()
    if not username or not code:
        return ""
    return f"https://t.me/{username}?start=ref_{code}"


def _link_payload(link: dict | None, telegram_id: int) -> dict:
    reward_cents = int(link["reward_cents"]) if link else int(REFERRAL_REWARD_CENTS)
    user = store.get_user(telegram_id) or {}
    return {
        "link": _referral_url(link["code"]) if link else "",
        "code": link["code"] if link else "",
        "active": bool(link["active"]) if link else False,
        "uses": int(link["uses"] or 0) if link else 0,
        "reward_cents": reward_cents,
        "reward_usd": f"{reward_cents / 100:.2f}",
        "referral_count": int(user.get("referral_count") or 0),
        "referral_rewards": int(user.get("referral_rewards") or 0),
    }


@app.get("/api/referral-info")
def referral_info() -> dict:
    username = _get_bot_username()
    return {
        "ok": True,
        "bot_username": username,
        "link_prefix": f"https://t.me/{username}?start=ref_" if username else "",
        "default_reward_cents": int(REFERRAL_REWARD_CENTS),
        "default_reward_usd": f"{REFERRAL_REWARD_CENTS / 100:.2f}",
        "legacy_referrals_per_reward": REFERRALS_PER_REWARD,
    }


@app.get("/api/users/{telegram_id}/referral-link")
def get_user_referral_link(telegram_id: int) -> dict:
    if not store.get_user(telegram_id):
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    link = store.get_active_referral_link(telegram_id)
    return {"ok": True, **_link_payload(link, telegram_id)}


@app.post("/api/users/{telegram_id}/referral-link")
def save_user_referral_link(telegram_id: int, body: dict) -> dict:
    """توليد/تحديث رابط إحالة للمستخدم بمكافأة يحدّدها المالك لكل إحالة."""
    if not store.get_user(telegram_id):
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    if not _get_bot_username():
        raise HTTPException(status_code=503, detail="تعذّر معرفة اسم البوت من تيليجرام")
    try:
        reward_cents = int(body.get("reward_cents", REFERRAL_REWARD_CENTS))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="قيمة مكافأة الإحالة غير صالحة")
    if reward_cents < 0 or reward_cents > 1_000_000:
        raise HTTPException(status_code=400, detail="قيمة المكافأة يجب أن تكون بين 0 و 10000$")
    rotate = bool(body.get("rotate"))
    existing = store.get_active_referral_link(telegram_id)
    link = store.create_or_update_referral_link(telegram_id, reward_cents, rotate=rotate)
    if not link:
        raise HTTPException(status_code=400, detail="تعذّر إنشاء رابط الإحالة")
    url = _referral_url(link["code"])
    if not url:
        raise HTTPException(status_code=503, detail="تعذّر معرفة اسم البوت من تيليجرام")
    action = "توليد رابط إحالة" if (not existing or rotate) else "تحديث مكافأة إحالة"
    store.add_admin_action(
        action,
        str(telegram_id),
        f"المكافأة {reward_cents / 100:.2f}$ لكل إحالة — الرمز {link['code']}",
    )
    return {"ok": True, **{**_link_payload(link, telegram_id), "link": url}}


@app.post("/api/users/{telegram_id}/referral-link/send")
def send_user_referral_link(telegram_id: int, body: dict | None = None) -> dict:
    """إرسال رابط الإحالة للمستخدم في محادثة البوت مع رسالة جاهزة."""
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    link = store.get_active_referral_link(telegram_id)
    if not link or not link.get("active"):
        raise HTTPException(status_code=400, detail="ولّد رابط الإحالة أولاً قبل إرساله")
    url = _referral_url(link["code"])
    if not url:
        raise HTTPException(status_code=503, detail="تعذّر معرفة اسم البوت من تيليجرام")
    body = body or {}
    custom = str(body.get("text", "")).strip()
    if custom:
        text = custom.replace("{link}", url)
        if url not in text:
            text = text + "\n" + url
    else:
        from i18n import T, lang_of

        language = lang_of(user.get("language"))
        text = T[language]["referral_share_message"].format(
            link=url, reward=f"{int(link['reward_cents']) / 100:.2f}"
        )
    notification_id, _command_id = _queue_notify(telegram_id, text, kind="referral")
    store.add_admin_action(
        "إرسال رابط إحالة",
        str(telegram_id),
        f"المكافأة {int(link['reward_cents']) / 100:.2f}$ — {url}",
    )
    return {"ok": True, "notification_id": notification_id, "link": url, "text": text}


@app.post("/api/users/{telegram_id}/gift")
def grant_gift(telegram_id: int, body: dict) -> dict:
    """إضافة مبلغ كهدية فوق الرصيد الحالي (لا يستبدله) مع إشعار المستخدم."""
    user = store.get_user(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    try:
        amount_cents = int(body.get("amount_cents", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="مبلغ الهدية غير صالح")
    if amount_cents <= 0:
        raise HTTPException(status_code=400, detail="مبلغ الهدية يجب أن يكون أكبر من صفر")
    if amount_cents > 1_000_000:
        raise HTTPException(status_code=400, detail="مبلغ الهدية كبير جداً (الحد 10000$)")
    note = str(body.get("note", "")).strip()[:300]
    before = int(user["balance_cents"])
    reason = "هدية من الإدارة" + (f" — {note}" if note else "")
    updated = store.adjust_balance(telegram_id, amount_cents, reason)
    if not updated:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    from i18n import T, lang_of

    language = lang_of(updated.get("language"))
    text = T[language]["gift_added"].format(
        amount=f"{amount_cents / 100:.2f}",
        balance=f"{updated['balance_cents'] / 100:.2f}",
    )
    if note:
        text += "\n📝 " + note
    notification_id, _command_id = _queue_notify(telegram_id, text, kind="gift")
    store.add_admin_action(
        "إضافة هدية رصيد",
        str(telegram_id),
        f"+{amount_cents / 100:.2f}$ — الرصيد {before / 100:.2f}$ ← {updated['balance_cents'] / 100:.2f}$ — {note or 'بدون ملاحظة'}",
    )
    return {
        "ok": True,
        "amount_cents": amount_cents,
        "amount_usd": f"{amount_cents / 100:.2f}",
        "balance_cents": updated["balance_cents"],
        "balance_usd": f"{updated['balance_cents'] / 100:.2f}",
        "previous_balance_cents": before,
        "notification_id": notification_id,
        "notified": True,
    }


def _fetch_telegram_identity(telegram_id: int) -> tuple[str, str] | None:
    """يجلب (username، الاسم الظاهر) من Telegram Bot API لمستخدم سبق أن بدأ البوت."""
    if not BOT_TOKEN:
        return None
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getChat?chat_id={int(telegram_id)}"
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not data.get("ok"):
        return None
    result = data.get("result") or {}
    username = str(result.get("username") or "")
    full_name = " ".join(
        filter(None, [result.get("first_name") or "", result.get("last_name") or ""])
    )
    return username, full_name


@app.post("/api/users/sync")
def users_sync(body: dict | None = None) -> dict:
    """مزامنة اسم الحساب واسم المستخدم لكل المستخدمين من تيليجرام."""
    force = bool((body or {}).get("force"))
    targets = (
        store.list_users(limit=5000)
        if force
        else store.users_missing_identity(limit=500)
    )
    updated = failed = 0
    for item in targets:
        uid = int(item["telegram_id"])
        identity = _fetch_telegram_identity(uid)
        if identity is None:
            failed += 1
            continue
        username, full_name = identity
        if username or full_name:
            store.update_user_identity(uid, username or None, full_name or None)
            updated += 1
        else:
            failed += 1
    store.add_admin_action("مزامنة بيانات المستخدمين", str(len(targets)), f"محدّث {updated} — فشل {failed}")
    return {"ok": True, "checked": len(targets), "updated": updated, "failed": failed}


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
    items = store.list_categories(active_only=False)
    for item in items:
        item["task_count"] = store.category_task_count(item["key"])
    return {"items": items}


@app.post("/api/categories")
def categories_save(body: dict) -> dict:
    key = str(body.get("key", "")).strip().lower().replace(" ", "_")
    label = str(body.get("label_ar", "")).strip()
    if not key or not label:
        raise HTTPException(status_code=400, detail="المفتاح والاسم بالعربية مطلوبان")
    if not re.fullmatch(r"[a-z0-9_]{2,40}", key):
        raise HTTPException(
            status_code=400,
            detail="المفتاح يجب أن يتكون من حروف إنجليزية صغيرة وأرقام وشرطة سفلية فقط (2-40 حرفاً)",
        )
    existing = store.get_category(key)
    if body.get("create_only") and existing:
        raise HTTPException(status_code=409, detail="هذا المفتاح مستخدم بالفعل لنوع آخر")

    def _int(name: str, default: int) -> int:
        try:
            return int(body.get(name, default))
        except (TypeError, ValueError):
            return default

    points_min = _int("points_min", 1)
    points_max = _int("points_max", 1)
    daily_limit = _int("daily_limit", 0)
    if points_min < 0 or points_max < 0:
        raise HTTPException(status_code=400, detail="النقاط لا يمكن أن تكون سالبة")
    if points_max < points_min:
        raise HTTPException(status_code=400, detail="أعلى نقاط يجب أن يكون أكبر من أو يساوي أقل نقاط")
    if daily_limit < 0:
        raise HTTPException(status_code=400, detail="الحد اليومي لا يمكن أن يكون سالباً")
    gender = str(body.get("gender", "any")).strip().lower()
    if gender not in ("any", "male", "female"):
        raise HTTPException(status_code=400, detail="الفئة المستهدفة غير صالحة")
    sort_order = None
    if body.get("sort_order") not in (None, ""):
        sort_order = max(0, _int("sort_order", 999))
    active_raw = body.get("active", True)
    if isinstance(active_raw, str):
        active = active_raw.strip().lower() not in ("0", "false", "no", "off")
    else:
        active = bool(active_raw)
    theme_key = str(body.get("theme_key", "")).strip().lower().replace(" ", "_")
    theme_title = str(body.get("theme_title", "")).strip()
    group_name = str(body.get("group_name", "")).strip() or theme_title or "عام"
    item = store.upsert_category(
        key,
        label,
        str(body.get("label_en", "")),
        str(body.get("icon", "📸")),
        group_name,
        points_min,
        points_max,
        daily_limit,
        active,
        theme_key,
        theme_title,
        gender=gender,
        sort_order=sort_order,
    )
    if not item:
        raise HTTPException(status_code=400, detail="تعذّر حفظ النوع")
    store.add_admin_action(
        "تعديل نوع صورة" if existing else "إضافة نوع صورة",
        key,
        f"{label} — {item['points_min']}-{item['points_max']} نقطة — القسم {item.get('theme_title') or item.get('theme_key')}",
    )
    return {"ok": True, "item": item}


@app.patch("/api/categories/{key}")
def categories_toggle(key: str, active: int = 1) -> dict:
    if not store.set_category_active(key, bool(active)):
        raise HTTPException(status_code=404, detail="النوع غير موجود")
    store.add_admin_action("تفعيل نوع" if active else "تعطيل نوع", key)
    return {"ok": True}


@app.delete("/api/categories/{key}")
def categories_delete(key: str) -> dict:
    if not store.get_category(key):
        raise HTTPException(status_code=404, detail="النوع غير موجود")
    if store.category_task_count(key) > 0:
        raise HTTPException(
            status_code=409,
            detail="لا يمكن حذف هذا النوع لوجود مهام مرتبطة به. عطّله بدلاً من ذلك.",
        )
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
            _queue_notify(int(result["user_id"]), text, kind="withdrawal")
            notified = True
    store.add_admin_action(
        "سحب",
        str(withdrawal_id),
        f"{status} — مستخدم {result['user_id']} — {result['amount_cents'] / 100:.2f}$",
    )
    return {"ok": True, "notified": notified}


@app.get("/media/{file_path:path}")
def serve_media(file_path: str):
    """يخدم ملفات الوسائط محلياً، ويستعيدها من التخزين المشفّر إن كانت مفقودة."""
    relative = media_storage.relative_path(file_path)
    base = Path(store.MEDIA_DIR).resolve()
    local = (base / relative).resolve()
    try:
        local.relative_to(base)
    except ValueError:
        raise HTTPException(status_code=404, detail="الملف غير موجود")
    if local.exists() and local.is_file():
        return FileResponse(local)
    if media_storage.restore_file(relative) and local.exists():
        return FileResponse(local)
    raise HTTPException(status_code=404, detail="الملف غير موجود")


@app.get("/api/media/status")
def media_status() -> dict:
    return {"ok": True, **media_storage.status()}


@app.post("/api/media/sync")
def media_sync(body: dict | None = None) -> dict:
    """مزامنة كل ملفات الوسائط المحلية إلى التخزين المشفّر الدائم."""
    force = bool((body or {}).get("force"))
    result = media_storage.sync_all(force=force)
    store.add_admin_action(
        "مزامنة الصور",
        "all",
        f"رُفع {result.get('uploaded', 0)} — فشل {result.get('failed', 0)} — تُخطّي {result.get('skipped', 0)}",
    )
    return {"ok": result.get("ok", False), **result}


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=DASHBOARD_PORT)


if __name__ == "__main__":
    main()
