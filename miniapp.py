"""Private HTTP interface, sharing the running bot's in-memory data."""
import copy,json,logging,os
from pathlib import Path
from aiohttp import web
from miniapp_auth import verify,snapshot
from miniapp_actions import change

log=logging.getLogger("cb-miniapp")

async def start(b,bot):
    if not b.ADMIN_IDS or len(b.ALLOWED_CHATS)!=1:
        raise RuntimeError("Mini App requires explicit ADMIN_IDS and exactly one ALLOWED_CHATS")
    chat=next(iter(b.ALLOWED_CHATS))
    members={u:n for u,n in b.data.get("bind",{}).items() if u.isdigit() and n in b.EMPLOYEES}
    if not all(str(u) in members for u in b.ADMIN_IDS) or len(set(members.values()))!=len(members):
        raise RuntimeError("Mini App requires unique confirmed bindings")
    token=b.get_token()
    from aiogram.types import InlineKeyboardMarkup
    @web.middleware
    async def headers(request,handler):
        response=await handler(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        return response
    async def root(request):
        return web.Response(text=(Path(__file__).parent/"miniapp_live.html").read_text(encoding="utf-8"),content_type="text/html")
    async def health(request):
        return web.json_response({"status":"ok","app":"cb-office"})
    async def api(request):
        try:
            body=await request.json()
            uid=verify(body.get("initData"),token)
            emp=members.get(str(uid))
            if not emp or b.data.get("bind",{}).get(str(uid))!=emp: raise ValueError()
            admin=uid in b.ADMIN_IDS
        except Exception:
            return web.json_response({"error":"Нет доступа. Открой приложение из Telegram или обратись к руководителю."},status=403)
        warnings=[]
        if request.path=="/api/action":
            before=copy.deepcopy(b.data)
            try:
                fields=body.get("fields",{})
                if not isinstance(fields,dict): raise ValueError("Проверь данные")
                notes=change(b,emp,admin,uid,chat,body.get("action"),fields)
                tmp=b.DATA_FILE.with_name(b.DATA_FILE.name+".mini-tmp")
                tmp.write_text(json.dumps(b.data,ensure_ascii=False,indent=1,allow_nan=False),encoding="utf-8")
                os.replace(tmp,b.DATA_FILE)
                b.DIRTY["flag"]=True
            except (ValueError,TypeError,KeyError) as e:
                b.data.clear(); b.data.update(before)
                return web.json_response({"error":str(e) if isinstance(e,ValueError) else "Проверь данные"},status=400)
            except Exception:
                b.data.clear(); b.data.update(before)
                log.exception("Mini App write failed")
                return web.json_response({"error":"Не удалось сохранить данные"},status=500)
            for target,msg,buttons,pin in notes:
                try:
                    kw={"parse_mode":None}
                    if buttons: kw["reply_markup"]=InlineKeyboardMarkup(inline_keyboard=buttons)
                    sent=await bot.send_message(target,msg,**kw)
                    if pin:
                        try: await sent.pin(disable_notification=True)
                        except Exception: pass
                except Exception:
                    log.warning("Mini App notification failed")
                    warnings.append("Данные сохранены, уведомление не доставлено")
        return web.json_response({**snapshot(b,emp,admin,uid,chat,members),"warning":warnings[0] if warnings else ""})
    app=web.Application(client_max_size=48*1024,middlewares=[headers])
    app.router.add_get("/",root)
    app.router.add_get("/health",health)
    app.router.add_post("/api/state",api)
    app.router.add_post("/api/action",api)
    runner=web.AppRunner(app,access_log=None)
    await runner.setup()
    await web.TCPSite(runner,"0.0.0.0",int(os.getenv("PORT","3000"))).start()
    log.info("Mini App HTTP started")
    return runner
