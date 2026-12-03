"""Shared month closing and audited corrections of archived bonus totals."""
import copy
import math
import re
import office_projects as op

def require(ok,msg):
    if not ok: raise ValueError(msg)

def close_month(b,actor,expected=None):
    period=op.previous(b)
    require(expected is None or expected==period,"Расчётный месяц изменился. Обнови страницу.")
    names=b.premium_list()
    require(bool(names),"Нет мотивационных карт")
    require(not any(period in b.data["kpi_history"].get(n,{}) for n in names),"Месяц уже закрыт")
    snapshots={}
    # Freeze every card before clearing a single fact; compute from exactly those snapshots.
    for n in names:
        card=b.data["kpi"].get(n)
        require(bool(card),f"{n}: нет карты KPI")
        card=op.effective(b,n,copy.deepcopy(card),period)
        require(abs(sum(i["weight"] for i in card.values())-100)<1e-6,f"{n}: сумма весов должна быть 100%")
        total=0.0
        for i in card.values():
            result=b.kpi_result(i)
            require(result is not None and math.isfinite(result),f"{n}: внеси все факты")
            i["result"]=round(result,4)
            i["contribution"]=round(i["weight"]*result/100,4)
            total+=i["weight"]*result/100
        snapshots[n]={"percent":round(total,1),"items":card,"closed_at":b.now_msk().isoformat(timespec="seconds"),"closed_by":actor}
    for n,record in snapshots.items():
        b.data["kpi_history"].setdefault(n,{})[period]=record
    for n in names:
        for i in b.data["kpi"][n].values():
            i["fact"]=None
    return period,{n:r["percent"] for n,r in snapshots.items()}

def correct(b,period,values,actor,reason):
    """Explicit manager-confirmed totals, without inventing historical facts."""
    require(isinstance(period,str) and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",period) and period<=op.previous(b),"Укажи завершившийся месяц YYYY-MM")
    require(isinstance(values,dict) and bool(values),"Нет значений")
    require(isinstance(reason,str) and 0<len(reason.strip())<=500,"Укажи причину")
    require(all(n in b.data["kpi"] or n in b.data["kpi_history"] for n in values),"Не найдена карта сотрудника")
    require(all(type(v) in (float,int) and math.isfinite(v) and 0<=v<=10000 for v in values.values()),"Некорректный процент")
    # Do not create a partial archive that would block a normal close.
    require(all(period in b.data["kpi_history"].get(n,{}) for n in values)
        or set(b.premium_list()).issubset(values),"Для восстановления незакрытого месяца укажи все карты")
    for n,v in values.items():
        hist=b.data["kpi_history"].setdefault(n,{})
        old=hist.get(period)
        if old and old.get("corrected") and old["percent"]==v: continue
        rev=copy.deepcopy(old.get("revisions",[])) if old else []
        prior=copy.deepcopy({k:x for k,x in old.items() if k!="revisions"}) if old else None
        rev.append({"before":prior,"at":b.now_msk().isoformat(timespec="seconds"),"by":actor,"reason":reason.strip()})
        # Original snapshot retained in revision audit; corrected total is not a fabricated item-by-item breakdown.
        hist[period]={"percent":round(v,1),"items":{},"corrected":True,"corrected_by":actor,"corrected_at":b.now_msk().isoformat(timespec="seconds"),"reason":reason.strip(),"revisions":rev}
    return {n:b.data["kpi_history"][n][period]["percent"] for n in values}
