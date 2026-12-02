"""Offline smoke/regression checks. All identities and data are synthetic."""
import asyncio,copy,hashlib,hmac,json,os,tempfile,time
from pathlib import Path
from urllib.parse import urlencode
import aiohttp
import bot as b
from miniapp_auth import verify,snapshot
from miniapp_actions import change
from miniapp import start

TOKEN="test:synthetic"
def signed(uid,when=None):
    fields={"auth_date":str(int(time.time() if when is None else when)),"user":json.dumps({"id":uid},separators=(",",":"))}
    key=hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    fields["hash"]=hmac.new(key,"\n".join(f"{k}={v}" for k,v in sorted(fields.items())).encode(),hashlib.sha256).hexdigest()
    return urlencode(fields)

class FakeTelegram:
    async def send_message(self,*args,**kwargs): return self
    async def pin(self,**kwargs): pass

def rejected(fn):
    try: fn()
    except (ValueError,KeyError): return
    raise AssertionError("Unexpected authorization or invalid operation")

async def test():
    names=list(b.EMPLOYEES)
    manager,worker,other=names[:3]
    b.ADMIN_IDS={101}; b.ALLOWED_CHATS={-10001}
    b.data=copy.deepcopy(b.DEFAULT_DATA)
    b.data["bind"]={"101":manager,"102":worker,"103":other}
    b.data["kpi"]={worker:{"a":{"name":"Synthetic KPI","weight":100,"plan":100,"fact":None,"type":"больше"}},other:{"b":{"name":"Other KPI","weight":100,"plan":0,"fact":None,"type":"меньше"}}}
    b.get_token=lambda:TOKEN
    b.premium_list=lambda:[worker,other]
    assert verify(signed(102),TOKEN)==102
    rejected(lambda:verify(signed(102)+"&extra=x",TOKEN))
    rejected(lambda:verify(signed(102,time.time()-30000),TOKEN))
    rejected(lambda:verify(signed(102),TOKEN+"wrong"))
    os.environ["PORT"]="0"
    with tempfile.TemporaryDirectory() as tmp:
        b.DATA_FILE=Path(tmp)/"synthetic.json"
        runner=await start(b,FakeTelegram())
        try:
            port=runner.addresses[0][1]
            async with aiohttp.ClientSession() as s:
                base=f"http://127.0.0.1:{port}"
                async def call(uid,action=None,fields=None,expected=200):
                    url=base+("/api/action" if action else "/api/state")
                    async with s.post(url,json={"initData":signed(uid),"action":action,"fields":fields or {}}) as r:
                        out=await r.json()
                        assert r.status==expected,(r.status,out)
                        return out
                await call(999,expected=403)
                await call(102,"newtask",{"who":[worker],"what":"no","deadline":"2027-01-01"},expected=400)
                await call(101,"newtask",{"who":[worker,other],"what":"synthetic task","deadline":"2027-01-01"})
                assert len(b.data["tasks"])==2
                own=(await call(102))["data"]
                assert len(own["tasks"])==1 and list(own["kpi"])==[worker]
                tid=own["tasks"][0]["id"]
                foreign=next(x["id"] for x in b.data["tasks"] if x["id"]!=tid)
                await call(102,"complete",{"id":foreign},expected=400)
                await call(102,"extend",{"id":tid,"deadline":"2027-02-01"})
                assert b.data["tasks"][0]["deadline"]=="2027-02-01"
                await call(102,"complete",{"id":tid})
                assert b.data["tasks"][0]["done"]
                await call(101,"reopen",{"id":tid})
                assert not b.data["tasks"][0]["done"]
                await call(102,"fact",{"employee":other,"code":"b","fact":0},expected=400)
                await call(102,"fact",{"employee":worker,"code":"a","fact":120})
                assert b.premium_percent(worker)[0]==120
                await call(101,"closemonth",expected=400)
                await call(103,"fact",{"employee":other,"code":"b","fact":0})
                assert b.premium_percent(other)[0]==100
                await call(101,"closemonth")
                await call(101,"closemonth",expected=400)
                await call(101,"newvac",{"who":worker,"start":"2027-02-01","end":"2027-02-07"})
                await call(102,"newoff",{"date":"2027-02-08","why":"synthetic"})
                did=b.data["dayoffs"][0]["id"]
                assert (await call(103))["data"]["dayoffs"]==[]
                await call(103,"approve",{"id":did},expected=400)
                await call(101,"approve",{"id":did})
                await call(102,"newthanks",{"to":other,"why":"synthetic"})
                await call(101,"newbd",{"who":worker,"date":"15.03"})
                assert json.loads(b.DATA_FILE.read_text())==b.data
                async with s.get(base+"/") as r:
                    assert r.status==200 and r.headers["Cache-Control"]=="no-store"
                    assert "telegram-web-app.js" in await r.text()
        finally:
            await runner.cleanup()
    # Verify the dated group launch never fires early, outside the group, or twice.
    from datetime import timedelta
    class AnnouncementBot:
        def __init__(self): self.sent=[]; self.pinned=[]
        async def send_message(self, chat_id, text, **kwargs):
            from types import SimpleNamespace
            self.sent.append((chat_id,text,kwargs))
            return SimpleNamespace(message_id=42)
        async def pin_chat_message(self,chat_id,message_id,**kwargs):
            self.pinned.append((chat_id,message_id))
    ab=AnnouncementBot()
    b.MINIAPP_ENABLED=True
    b.save_data=lambda: None
    b.data["done"].pop(b.OFFICE_LAUNCH_KEY,None)
    assert not await b.office_launch(ab,b.OFFICE_LAUNCH_AT-timedelta(seconds=1))
    assert not await b.office_launch(ab,b.OFFICE_LAUNCH_AT+timedelta(hours=1))
    assert await b.office_launch(ab,b.OFFICE_LAUNCH_AT)
    assert not await b.office_launch(ab,b.OFFICE_LAUNCH_AT+timedelta(seconds=20))
    assert len(ab.sent)==1 and ab.sent[0][0]==-10001
    assert ab.sent[0][2]["reply_markup"].inline_keyboard[0][0].url==b.OFFICE_URL
    assert ab.pinned==[(-10001,42)]
    print("Mini App smoke tests passed")

if __name__=="__main__": asyncio.run(test())
