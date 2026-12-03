"""Short-lived browser sign-in codes issued only by the trusted Telegram bot."""
import hashlib
import secrets
import time

codes={}
sessions={}
last_issue={}
attempts=[]
def cleanup(now):
    for store in (codes,sessions):
        for key,val in list(store.items()):
            if val[1]<=now: store.pop(key,None)
    for key,val in list(last_issue.items()):
        if now-val>300: last_issue.pop(key,None)
    attempts[:]=[v for v in attempts if now-v<60]
def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()
def issue(uid,now=None):
    now=time.time() if now is None else now
    cleanup(now)
    if now-last_issue.get(uid,-1e20)<20: raise ValueError("Повтори через 20 секунд")
    for key,val in list(codes.items()):
        if val[0]==uid: codes.pop(key,None)
    code=secrets.token_urlsafe(12)
    codes[digest(code)]=(uid,now+300)
    last_issue[uid]=now
    return code
def exchange(code,now=None):
    now=time.time() if now is None else now
    cleanup(now)
    if len(attempts)>=60: raise ValueError("Слишком много попыток. Повтори через минуту")
    attempts.append(now)
    if not isinstance(code,str) or len(code.strip())!=16: raise ValueError("Неверный код")
    val=codes.pop(digest(code.strip()),None)
    if not val: raise ValueError("Код неверен или уже использован")
    session=secrets.token_urlsafe(32)
    sessions[digest(session)]=(val[0],now+28800)
    return session,val[0]
def user(session,now=None):
    now=time.time() if now is None else now
    cleanup(now)
    if not isinstance(session,str) or len(session)>100: return None
    val=sessions.get(digest(session))
    return val[0] if val else None
def revoke(session):
    if isinstance(session,str): sessions.pop(digest(session),None)
