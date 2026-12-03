"""Annual project register and period-specific binary project KPI."""
import math
import re
import uuid
from datetime import timedelta

START="2027-01"
CODE="проекты"
def previous(b):
    return (b.now_msk().replace(day=1)-timedelta(days=1)).strftime("%Y-%m")
def period(b):
    prev=previous(b)
    names=b.premium_list()
    return b.now_msk().strftime("%Y-%m") if names and all(prev in b.data["kpi_history"].get(n,{}) for n in names) else prev
def active(b,p=None):
    return bool(b.data.get("project_settings",{}).get("enabled")) and (p or period(b))>=START
def projects(b):
    return b.data.get("projects",[])
def score(b,employee,p):
    # Credit everyone assigned at the instant of a positive change.
    return 100 if any(e.get("kind")=="progress" and e["at"][:7]==p and e["new"]>e["old"] and employee in e["members"]
        for pr in projects(b) for e in pr["history"]) else 0
def effective(b,employee,card,p=None):
    p=p or period(b)
    out={k:dict(v) for k,v in card.items()}
    if CODE in out and active(b,p):
        out[CODE].update(plan=100,fact=score(b,employee,p),type="больше",automatic=True)
    return out
def need(ok,msg="Недостаточно прав"):
    if not ok: raise ValueError(msg)
def text(x,limit):
    need(isinstance(x,str) and 0<len(x.strip())<=limit,"Заполни текст")
    return x.strip()
def members(b,x):
    need(isinstance(x,list) and all(isinstance(n,str) and n in b.EMPLOYEES for n in x),"Проверь участников")
    return list(dict.fromkeys(x))
def event(b,emp,kind,**fields):
    return dict(kind=kind,at=b.now_msk().isoformat(timespec="seconds"),by=emp,**fields)
def import_config(b,payload,emp):
    """Idempotent additive import, does not replace tasks, cards or existing projects."""
    need(isinstance(payload,dict),"Неверный файл")
    mission=text(payload.get("mission"),2000)
    rows=payload.get("projects")
    need(isinstance(rows,list) and 1<=len(rows)<=100,"Неверный список проектов")
    existing=projects(b)
    seen={p["id"] for p in existing}
    added=[]
    for row in rows:
        need(isinstance(row,dict),"Неверный проект")
        pid=row.get("id")
        need(isinstance(pid,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",pid),"Неверный ID проекта")
        if pid in seen: continue
        year=row.get("year")
        need(type(year) is int and 2027<=year<=2100,"Неверный год")
        added.append(dict(id=pid,year=year,title=text(row.get("title"),300),description=text(row.get("description"),1500),members=[],progress=0,history=[]))
        seen.add(pid)
    b.data["projects"]=existing+added
    b.data["project_settings"]={"enabled":True,"mission":mission}
    return len(added)
def change_project(b,emp,admin,a,f):
    if a=="projectnew":
        need(admin)
        year=f.get("year")
        need(type(year) in (int,float) and math.isfinite(year) and int(year)==year and 2027<=year<=2100,"Проверь год")
        names=members(b,f.get("members",[]))
        pr=dict(id=uuid.uuid4().hex,year=int(year),title=text(f.get("title"),300),description=text(f.get("description"),1500),members=names,progress=0,
                history=[event(b,emp,"members",old=[],new=names)])
        b.data.setdefault("projects",[]).append(pr)
        return []
    pr=next((p for p in projects(b) if p["id"]==f.get("project_id")),None)
    need(pr is not None,"Проект не найден")
    if a=="projectmembers":
        need(admin)
        names=members(b,f.get("members",[]))
        if pr["members"]!=names:
            pr["history"].append(event(b,emp,"members",old=list(pr["members"]),new=names))
            pr["members"]=names
    elif a=="projectprogress":
        need(admin or emp in pr["members"])
        val=f.get("progress")
        need(type(val) in (float,int) and math.isfinite(val) and int(val)==val and 0<=val<=100,"Целое число от 0 до 100")
        need(f.get("expected")==pr["progress"],"Прогресс уже изменился. Обнови страницу.")
        need(val!=pr["progress"],"Процент не изменился")
        need(val>pr["progress"] or admin,"Снижать прогресс может только руководитель")
        comment=text(f.get("comment"),500)
        pr["history"].append(event(b,emp,"progress",old=pr["progress"],new=int(val),comment=comment,members=list(pr["members"])))
        pr["progress"]=int(val)
    else: raise ValueError("Неизвестная операция")
    return []
