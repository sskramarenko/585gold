"""Telegram-signed authentication and restricted snapshot for C&B Office."""
import hashlib,hmac,json,time
import office_projects as op
from urllib.parse import parse_qsl

def verify(raw,token,now=None):
    if not isinstance(raw,str) or not 0<len(raw)<=16000: raise ValueError("Нет Telegram-сессии")
    pairs=parse_qsl(raw,keep_blank_values=True,strict_parsing=True)
    f=dict(pairs)
    if len(f)!=len(pairs): raise ValueError("Повтор поля")
    received=f.pop("hash","")
    key=hmac.new(b"WebAppData",token.encode(),hashlib.sha256).digest()
    check="\n".join(f"{k}={v}" for k,v in sorted(f.items()))
    expected=hmac.new(key,check.encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(received,expected): raise ValueError("Неверная подпись")
    if not -60 <= (time.time() if now is None else now)-int(f["auth_date"]) <= 28800: raise ValueError("Сессия истекла")
    uid=json.loads(f["user"])["id"]
    if type(uid) is not int or uid<=0: raise ValueError("Неверный ID")
    return uid

def snapshot(b,emp,admin,uid,chat,members):
    d=b.data
    tasks=[{k:t[k] for k in ("id","what","who","deadline","done","closed_at","closed_by") if k in t} for t in d["tasks"] if admin or emp in t["who"]]
    kpi={n:[{"code":c,**x} for c,x in op.effective(b,n,card).items()] for n,card in d["kpi"].items() if admin or n==emp}
    history={n:{p:{k:x[k] for k in ("percent","items","closed_at","closed_by","corrected","corrected_at","corrected_by","reason") if k in x} for p,x in hist.items()} for n,hist in d["kpi_history"].items() if admin or n==emp}
    offs=[{k:x[k] for k in ("id","who","date","why","status") if k in x} for x in d["dayoffs"] if admin or x.get("user_id")==uid]
    return {"role":emp,"admin":admin,"staff":list(b.EMPLOYEES),"managers":sorted({n for u,n in members.items() if int(u) in b.ADMIN_IDS}),"data":{
        "tasks":tasks,"kpi":kpi,"history":history,"vac":[{k:v[k] for k in ("who","start","end")} for v in d["vacations"]],
        "dayoffs":offs,"thanks":[{"to":x["to"],"from":x["from"],"why":x.get("why",""),"date":x["when"]} for x in d["thanks"]],
        "bd":[{"who":n,"date":v} for n,v in d["birthdays"].items()],
        "scores":{x["name"]:x["points"] for x in d["scores"].get(str(chat),{}).values()},"next":d["next_id"],"projects":d.get("projects",[]),"mission":d.get("project_settings",{}).get("mission",""),"kpiPeriod":op.period(b),"closePeriod":op.previous(b),"canClose":admin and not any(op.previous(b) in d["kpi_history"].get(n,{}) for n in b.premium_list())}}
