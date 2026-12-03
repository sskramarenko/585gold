"""Mutations for the shared bot state. Never accept a client-supplied database."""
import copy,math,re,uuid
import office_projects as op
from datetime import date,datetime,timedelta

def req(ok,msg="Недостаточно прав"):
    if not ok: raise ValueError(msg)
def txt(x,n=500):
    req(isinstance(x,str) and 0<len(x.strip())<=n,"Проверь текст")
    return x.strip()
def day(x):
    req(isinstance(x,str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",x),"Проверь дату")
    return date.fromisoformat(x).isoformat()
def num(x,maxval=1e12):
    req(type(x) in (int,float) and math.isfinite(x) and 0<=x<=maxval,"Проверь число")
    return float(x)

def change(b,emp,admin,uid,chat,a,f):
    d=b.data
    today=b.now_msk().date().isoformat()
    notes=[]
    def manager(): req(admin)
    def employee(n):
        req(isinstance(n,str) and n in b.EMPLOYEES,"Сотрудник не найден")
        return n
    def note(s,target=chat,buttons=None,pin=False):
        notes.append((target,s,buttons,pin))
    if a in ("projectnew","projectmembers","projectprogress"):
        return op.change_project(b,emp,admin,a,f)
    if a=="newtask":
        manager()
        names=f.get("who")
        req(isinstance(names,list) and 1<=len(names)<=len(b.EMPLOYEES),"Выбери исполнителя")
        names=list(dict.fromkeys(employee(n) for n in names))
        what=txt(f.get("what")); deadline=day(f.get("deadline"))
        for n in names:
            i=b.next_id()
            d["tasks"].append(dict(id=i,what=what,who=[n],deadline=deadline,author=emp,chat=chat,created=today,done=False,warned=False,overdue_at=""))
            note(f"Поручение №{i}\n{what}\nКому: {n}\nСрок: {deadline}\nПоставил: {emp}",buttons=[[{"text":"Выполнено","callback_data":f"t:done:{i}"},{"text":"+3 дня","callback_data":f"t:post:{i}"}]],pin=True)
    elif a in ("complete","extend","cancel","reopen"):
        t=next((x for x in d["tasks"] if x["id"]==f.get("id")),None)
        req(t is not None and (admin or emp in t["who"]),"Поручение недоступно")
        if a=="complete":
            req(not t["done"],"Уже закрыто")
            t.update(done=True,closed_at=today,closed_by=emp)
        elif a=="extend":
            req(not t["done"],"Поручение закрыто")
            t.update(deadline=day(f.get("deadline")),warned=False,overdue_at="")
        elif a=="cancel":
            manager(); req(not t["done"],"Поручение закрыто")
            d["tasks"].remove(t)
        else:
            manager(); req(t["done"],"Уже в работе")
            t.update(done=False,warned=False,overdue_at="")
            t.pop("closed_at",None); t.pop("closed_by",None)
        labels={"complete":"выполнено","extend":"новый срок "+t["deadline"],"cancel":"снято","reopen":"снова в работе"}
        dest=t.get("chat",chat)
        if dest not in b.ALLOWED_CHATS and dest not in b.ADMIN_IDS: dest=chat
        note(f"Поручение №{t['id']}: {labels[a]}\n{emp}",dest)
    elif a in ("fact","editkpi","addkpi","delkpi"):
        n=employee(f.get("employee"))
        req(admin or (a=="fact" and n==emp))
        card=d["kpi"].get(n)
        req(isinstance(card,dict),"Мотивационная карта не найдена")
        code=f.get("code")
        if a=="addkpi":
            code="web_"+uuid.uuid4().hex[:12]
            item={"name":txt(f.get("name"),100),"fact":None}
        else:
            req(isinstance(code,str) and code in card,"Показатель изменён. Обнови страницу")
            item=card[code]
            if code==op.CODE and op.active(b):
                req(a=="editkpi","Проектный KPI рассчитывается автоматически")
                req(f.get("plan")==100 and f.get("type")=="больше","План 100 и направление закреплены")
        if a=="fact": item["fact"]=num(f.get("fact"))
        elif a=="delkpi":
            req(len(card)>1,"Нельзя удалить последний показатель")
            del card[code]
        else:
            direction=f.get("type")
            req(direction in ("больше","меньше"),"Проверь направление")
            item.update(weight=num(f.get("weight"),100),plan=num(f.get("plan")),type=direction)
            card[code]=item
    elif a=="closemonth":
        manager()
        period=(b.now_msk().replace(day=1)-timedelta(days=1)).strftime("%Y-%m")
        names=b.premium_list()
        req(all(d["kpi"].get(n) for n in names),"Не все карты созданы")
        req(not any(period in d["kpi_history"].get(n,{}) for n in names),"Месяц уже закрыт")
        for n in names:
            c=op.effective(b,n,d["kpi"][n],period)
            req(all(i["fact"] is not None for i in c.values()) and abs(sum(i["weight"] for i in c.values())-100)<1e-6,"Внеси все факты и проверь веса")
        for n in names:
            total,_,_=b.premium_percent(n,period); c=d["kpi"][n]
            d["kpi_history"].setdefault(n,{})[period]={"percent":round(total,1),"items":op.effective(b,n,c,period)}
            for i in c.values(): i["fact"]=None
    elif a=="newvac":
        manager(); n=employee(f.get("who")); start=day(f.get("start")); end=day(f.get("end"))
        req(start<=end,"Окончание раньше начала")
        d["vacations"]=[v for v in d["vacations"] if not(v["who"]==n and v["start"]==start)]
        d["vacations"].append(dict(who=n,start=start,end=end,warned=False,chat=chat))
        note(f"Отпуск: {n}, {start} — {end}")
    elif a=="newoff":
        when=day(f.get("date")); why=txt(f.get("why")); i=b.next_id()
        d["dayoffs"].append(dict(id=i,who=emp,user_id=uid,date=when,why=why,status="ждёт",chat=chat))
        for target in b.ADMIN_IDS:
            note(f"Заявка на отгул №{i}\n{emp}, {when}\n{why}",target,[[{"text":"Согласовать","callback_data":f"o:yes:{i}"},{"text":"Отклонить","callback_data":f"o:no:{i}"}]])
    elif a in ("approve","reject"):
        manager()
        x=next((x for x in d["dayoffs"] if x["id"]==f.get("id")),None)
        req(x is not None and x["status"]=="ждёт","Заявка уже обработана")
        x.update(status="согласован" if a=="approve" else "отклонён",by=emp)
        note(f"Отгул {x['date']}: {x['status']} ({emp})",x["user_id"])
    elif a=="newthanks":
        n=employee(f.get("to")); req(n!=emp,"Себе спасибо не говорят")
        why=txt(f.get("why"))
        d["thanks"].append(dict(to=n,**{"from":emp},why=why,when=today,chat=chat))
        note(f"{emp} благодарит {n}\nЗа что: {why}")
    elif a=="newbd":
        manager(); n=employee(f.get("who")); v=txt(f.get("date"),5)
        d["birthdays"][n]=datetime.strptime(v+".2024","%d.%m.%Y").strftime("%d.%m")
    else: raise ValueError("Неизвестное действие")
    return notes
