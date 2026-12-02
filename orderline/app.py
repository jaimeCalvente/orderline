"""The web app: the service board, orders, call review, the menu, live updates, and (with the voice extra) the call
endpoints for the browser test page and Twilio."""

from __future__ import annotations

import asyncio
import contextlib
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocketException
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import HTTPConnection

from . import backup, drain, logs, privacy, warmup
from . import board as board_numbers
from .auth import Auth, LoginThrottle
from .config import Settings
from .demo import LiveDemo, seed_service
from .events import EventBus
from .hours import clock_text
from .menu import load_menu, translation_problems
from .session import is_withheld
from .store import ORDER_STATES, Store
from .texts import text
from .voice.routes import install_voice_routes

STATIC = Path(__file__).resolve().parent / "static"
PAGES = {"/": "board.html", "/orders": "orders.html", "/calls": "calls.html", "/menu": "menu.html",
         "/test-call": "test-call.html", "/privacy": "privacy.html"}

SESSION_COOKIE = "orderline_session"
LOCAL_CLIENTS = {"127.0.0.1", "::1", "localhost"}
FORWARDED = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "forwarded", "x-real-ip")
# Everything else needs a login. /twilio/* is checked by Twilio's signature and the stream token instead.
PUBLIC_PATHS = {"/login", "/api/login", "/api/logout", "/health"}
PUBLIC_PREFIXES = ("/twilio/", "/static/")


class LoginRequired(Exception):
    pass


STAFF_LANGUAGES = ("de", "en", "es")


class LanguageChoice(BaseModel):
    language: str


class PhoneDeletion(BaseModel):
    phone: str
    confirm: bool = False


class Decision(BaseModel):
    decision: str   # accept or reject


class Credentials(BaseModel):
    username: str
    password: str


class OrderState(BaseModel):
    state: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    menu = load_menu(settings.menu_path)
    tz = ZoneInfo(menu.restaurant.timezone)
    if not settings.demo and (problems := translation_problems(menu)):
        raise RuntimeError("The menu is not complete in every language the phone line takes:\n- " + "\n- ".join(problems))
    if not settings.demo and menu.restaurant.hours is None:
        # No hours block would mean "always open": the agent would promise pickups at 3 a.m. Only the demo may do that.
        raise RuntimeError("The menu has no 'hours:' block under 'restaurant:'. Outside demo mode the agent needs opening "
                           "hours to refuse orders when the restaurant is closed (see menus/tres-molinos.yaml).")
    db_path = settings.data_dir / ("demo.db" if settings.demo else "orderline.db")
    if settings.demo:
        for suffix in ("", "-wal", "-shm"):
            Path(f"{db_path}{suffix}").unlink(missing_ok=True)
    store = Store(db_path)
    auth = Auth(settings.data_dir / "users.db")
    throttle = LoginThrottle()
    events = EventBus()
    live: dict = {}

    if settings.demo:
        # The demo always shows a lunch service: its clock starts at 12:40 today, restaurant time, and runs normally.
        real_start = datetime.now(tz)
        demo_start = real_start.replace(hour=12, minute=40, second=0, microsecond=0)
        # ...on a day the restaurant is open (a Monday demo would otherwise show a closed restaurant).
        for _ in range(7):
            if menu.restaurant.hours is None or menu.restaurant.hours.is_open(demo_start):
                break
            demo_start += timedelta(days=1)

        def now() -> datetime:
            return demo_start + (datetime.now(tz) - real_start)
    else:
        def now() -> datetime:
            return datetime.now(tz)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        demo = None
        if settings.demo:
            await seed_service(store, menu, events, now=now(), minutes=100)  # from 11:00, when the restaurant opens
            demo = LiveDemo(store, menu, events, live, now=now)
            demo.start()
        retention = None if settings.demo else asyncio.create_task(privacy.retention_loop(store, settings))
        warming = None
        if not settings.demo and settings.engine == "local" and settings.warm_up:
            warming = asyncio.create_task(warmup.warm_up(settings, menu, app.state.warm))   # models ready before the first call
        yield
        if warming:
            warming.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await warming
        if retention:
            retention.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await retention
        if demo:
            await demo.stop()
        store.close()
        auth.close()

    # ---- login ---------------------------------------------------------------------------------------------------

    # Demo mode can run without a login so `uvicorn` just works on a laptop. Never when the app is reachable under
    # other host names than localhost, and never for a request that came through a proxy.
    demo_can_be_open = (settings.demo and settings.demo_open in ("local", "any")
                        and all(host in LOCAL_CLIENTS for host in settings.allowed_hosts))

    def open_without_login(conn: HTTPConnection) -> bool:
        if not demo_can_be_open or any(name in conn.headers for name in FORWARDED):
            return False
        return settings.demo_open == "any" or (conn.client is not None and conn.client.host in LOCAL_CLIENTS)

    def current_user(conn: HTTPConnection) -> str | None:
        user = auth.session_user(conn.cookies.get(SESSION_COOKIE))
        if user is None and open_without_login(conn):
            return "demo"
        return user

    def same_origin(conn: HTTPConnection) -> bool:
        """Browsers send Origin on WebSocket upgrades and cross-site requests; it has to be this site."""
        origin = conn.headers.get("origin")
        return origin is None or origin.split("://", 1)[-1] == conn.headers.get("host")

    async def guard(conn: HTTPConnection) -> None:
        """Runs before every route, HTTP and WebSocket alike, so a new route is protected unless listed as public."""
        path = conn.url.path
        if path.startswith("/twilio/"):
            return
        websocket = conn.scope["type"] == "websocket"
        if not same_origin(conn) and (websocket or conn.scope["method"] not in ("GET", "HEAD")):
            if websocket:
                raise WebSocketException(code=1008, reason="Cross-site connection")
            raise HTTPException(403, "Cross-site request")
        if path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES):
            return
        if path == "/health/detail" and not any(name in conn.headers for name in FORWARDED) and (
                conn.client is not None and conn.client.host in LOCAL_CLIENTS):
            return   # for the uptime monitor and the systemd unit on this machine; anyone else needs a login
        user = current_user(conn)
        if user:
            conn.state.user = user
            return
        if websocket:
            raise WebSocketException(code=1008, reason="Login required")
        raise LoginRequired

    app = FastAPI(title="Orderline", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
                  dependencies=[Depends(guard)])
    app.state.settings, app.state.store, app.state.menu, app.state.events, app.state.live = (
        settings, store, menu, events, live)
    app.state.auth = auth
    app.state.warm = {}

    @app.exception_handler(LoginRequired)
    async def login_required(request: Request, _: LoginRequired):
        if request.method == "GET" and not request.url.path.startswith("/api/") and request.url.path != "/health/detail":
            target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            return RedirectResponse(f"/login?{urlencode({'next': target})}", status_code=303)
        return JSONResponse({"detail": "Login required"}, status_code=401)

    @app.get("/login", include_in_schema=False)
    def login_page():
        return FileResponse(STATIC / "login.html", headers={"Cache-Control": "no-store"})

    @app.post("/api/login")
    def api_login(body: Credentials, request: Request, response: Response):
        client = request.client.host if request.client else "?"
        if throttle.blocked(client, body.username):
            raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
        user = auth.verify(body.username, body.password)
        if not user:
            throttle.failed(client, body.username)
            raise HTTPException(401, "Wrong username or password.")
        throttle.succeeded(client, body.username)
        token = auth.create_session(user, hours=settings.session_hours)
        secure = settings.secure_cookies
        if secure is None:
            secure = bool(settings.public_url and settings.public_url.startswith("https://"))
        response.set_cookie(SESSION_COOKIE, token, max_age=int(settings.session_hours * 3600), httponly=True,
                            samesite="strict", secure=secure, path="/")
        return {"user": user}

    @app.post("/api/logout")
    def api_logout(request: Request, response: Response):
        auth.end_session(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    def is_admin(request: Request) -> bool:
        """Admins may delete a caller's data. The open local demo has no accounts, so whoever is there may."""
        return auth.session_user(request.cookies.get(SESSION_COOKIE)) is None or auth.is_admin(request.state.user)

    @app.get("/api/me")
    def api_me(request: Request):
        open_ = auth.session_user(request.cookies.get(SESSION_COOKIE)) is None
        return {"user": request.state.user, "open": open_, "admin": is_admin(request),
                "language": None if open_ else auth.language(request.state.user)}

    @app.post("/api/me/language")
    def api_me_language(body: LanguageChoice, request: Request):
        """The board language of the signed-in user (staff see the board, and item names on tickets, in it)."""
        if body.language not in STAFF_LANGUAGES:
            raise HTTPException(422, f"Language must be one of {', '.join(STAFF_LANGUAGES)}")
        if auth.session_user(request.cookies.get(SESSION_COOKIE)) is not None:   # the open demo has no account to store it on
            auth.set_language(request.state.user, body.language)
        return {"language": body.language}
    app.state.now = now
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts), www_redirect=False)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), geolocation=(), microphone=(self)"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        if request.url.path.startswith("/api/") or request.url.path in PAGES or request.url.path == "/login":
            response.headers["Cache-Control"] = "no-store"
        return response

    def service_start() -> str:
        """Today's service starts at the local midnight; the board counts from there."""
        today = now().replace(hour=0, minute=0, second=0, microsecond=0)
        return today.isoformat(timespec="milliseconds")

    # ---- pages ---------------------------------------------------------------------------------------------------

    for route, page in PAGES.items():
        app.add_api_route(route, lambda page=page: FileResponse(STATIC / page), methods=["GET"], include_in_schema=False)

    @app.get("/calls/{call_id}", include_in_schema=False)
    def call_page(call_id: str):
        return FileResponse(STATIC / "call.html")

    @app.get("/static/{path:path}", include_in_schema=False)
    def static(path: str):
        target = (STATIC / path).resolve()
        if STATIC not in target.parents or not target.is_file():
            raise HTTPException(404)
        cache = "public, max-age=31536000, immutable" if path.startswith("fonts/") else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/health/detail")
    async def health_detail():
        """What an uptime monitor on this machine (or a signed-in admin) needs: can the agent take a call right now?
        503 when it can't. The public /health stays minimal."""
        from .voice.routes import voice_available

        checks: dict = {}
        try:
            store._one("SELECT 1 AS ok")
            checks["database"] = {"ok": True}
        except Exception as problem:
            checks["database"] = {"ok": False, "error": type(problem).__name__}
        free_mb = shutil.disk_usage(settings.data_dir).free // 2**20
        checks["disk"] = {"ok": free_mb >= 500, "free_mb": free_mb}
        if not settings.demo:
            try:
                voice = await asyncio.wait_for(asyncio.to_thread(voice_available, settings, menu.languages),
                                               settings.health_timeout + 5)
            except (TimeoutError, Exception):
                voice = {"available": False, "reason": "the voice check did not finish"}
            checks["voice"] = {"ok": bool(voice["available"]), **({} if voice["available"] else {"reason": voice["reason"]})}
            if settings.engine == "local":
                warm = app.state.warm
                checks["warm"] = {"ok": warmup.ready(warm), "done": bool(warm.get("done")), "steps": warm.get("steps", {})}
        warnings = []
        backup_age = backup.age_hours(settings.data_dir, "backup")
        if not settings.demo and (backup_age is None or backup_age > 36):
            warnings.append("no backup in the last 36 hours" if backup_age is not None else "no backup has run yet")
        drill_age = backup.age_hours(settings.data_dir, "drill")
        if not settings.demo and (drill_age is None or drill_age > 24 * 45):
            warnings.append("no restore drill in the last 45 days" if drill_age is not None else "no restore drill yet")
        ok = all(check["ok"] for check in checks.values())
        body = {"ok": ok, "demo": settings.demo, "live_calls": len(live), "draining": drain.is_draining(settings.data_dir),
                "checks": checks, "warnings": warnings,
                "backup_age_hours": backup_age and round(backup_age, 1), "drill_age_hours": drill_age and round(drill_age, 1)}
        return JSONResponse(body, status_code=200 if ok else 503)

    # ---- data ----------------------------------------------------------------------------------------------------

    def staff_language(request: Request) -> str:
        """The language the board is shown in: ?lang= (the page sends the signed-in user's choice), else English."""
        language = request.query_params.get("lang", "en")
        return language if language in STAFF_LANGUAGES else "en"

    def localized_lines(lines: list[dict], language: str) -> list[dict]:
        """Ticket lines with item, size and option names in the staff member's language, whatever language the caller
        ordered in (older orders, stored without option ids, keep the names they were saved with)."""
        out = []
        for line in lines:
            item = menu.items.get(line.get("item_id", ""))
            if item is None or "modifier_ids" not in line:
                out.append(line)
                continue
            out.append({**line, "name": menu.item_name(item.id, language),
                        "size_name": menu.size_name(line["size"], language) if line.get("size") else None,
                        "modifiers": [menu.modifiers[m].names.get(language) or menu.modifiers[m].names["en"]
                                      for m in line["modifier_ids"]],
                        "includes": [{"quantity": n * line["quantity"], "name": menu.item_name(i, language)}
                                     for i, n in item.includes]})
        return out

    def localized_order(order: dict, language: str) -> dict:
        return {**order, "lines": localized_lines(order["lines"], language)}

    @app.get("/api/board")
    def api_board(request: Request):
        language = staff_language(request)
        data = board_numbers.board(store, list(live.values()), since=service_start(), target_ms=settings.target_ms,
                                   timezone=tz, language=language, localize=lambda order: localized_order(order, language))
        restaurant = {"name": menu.restaurant.name, "city": menu.restaurant.city,
                      "currency": menu.locale.currency, "languages": menu.languages}
        return {**data, "restaurant": restaurant,
                "now": now().isoformat(timespec="seconds"), "demo": settings.demo, "engine": engine_info()}

    def engine_info() -> dict:
        if settings.engine == "realtime":
            return {"kind": "realtime", "label": "OpenAI Realtime", "detail": settings.openai_realtime_model,
                    "local_audio": False}
        return {"kind": "local", "label": "Self-hosted engine",
                "detail": f"faster-whisper {settings.whisper_model}, {settings.ollama_model}, Kokoro and Piper",
                "local_audio": True}

    @app.get("/api/calls")
    def api_calls():
        rows = store.calls(since=service_start(), limit=300)
        orders = {o["call_id"]: o for o in store.orders(since=service_start(), limit=1000)}
        out = []
        for row in rows:
            order = orders.get(row["id"])
            out.append({k: row[k] for k in ("id", "started_at", "ended_at", "phone", "caller_name", "language", "channel",
                                            "languages", "stage", "outcome", "staff_reason", "demo", "engine")}
                       | {"phone_withheld": row["channel"] == "twilio" and is_withheld(row["phone"]),
                          "live": row["id"] in live, "order": order and order["number"],
                          "subtotal": order and order["subtotal"], "items": row["cart"].get("items", 0)})
        return out

    @app.get("/api/calls/{call_id}")
    def api_call(call_id: str, request: Request):
        language = staff_language(request)
        row = store.call(call_id)
        if not row:
            raise HTTPException(404, "No such call")
        session = live.get(call_id)
        row = {**row, "phone_withheld": row["channel"] == "twilio" and is_withheld(row["phone"])}
        order = store.order_for_call(call_id)
        stored = row["cart"]
        row = {**row, "cart": {**stored, "lines": localized_lines(stored.get("lines", []), language)}}
        return {"call": row, "live": session.snapshot(language) if session else None, "timeline": store.timeline(call_id),
                "order": order and localized_order(order, language), "target_ms": settings.target_ms}

    @app.get("/api/calls/{call_id}/recording")
    def api_recording(call_id: str):
        row = store.call(call_id)
        if not row or not row["recording"]:
            raise HTTPException(404, "No recording for this call")
        path = settings.data_dir / "recordings" / Path(row["recording"]).name
        if not path.is_file():
            raise HTTPException(404, "Recording file missing")
        return FileResponse(path, media_type="audio/wav")

    @app.get("/api/orders")
    def api_orders(request: Request):
        language = staff_language(request)
        orders = store.orders(since=(now() - timedelta(hours=12)).isoformat(timespec="milliseconds"), limit=300)
        return [{**localized_order(order, language), "phone_withheld": is_withheld(order["phone"])} for order in orders]

    async def tell_caller(order: dict, accepted: bool) -> str:
        """Staff's decision reaches the caller: said on the line if they are still on it, else by SMS (when enabled and
        the number is real). Returns how: "call", "sms" or "not told"."""
        language = order["language"]
        pickup = datetime.fromisoformat(order["pickup_at"])
        words = text(language, "decided.accepted" if accepted else "decided.rejected", number=order["number"],
                     clock=clock_text(pickup, language))
        session = live.get(order["call_id"])
        if session is not None and not session.ended:
            session.announce(words)
            return "call"
        if settings.sms_to_callers and order["phone"] and not is_withheld(order["phone"]):
            try:
                await app.state.transfers.rest.send_sms(order["phone"], words)
                return "sms"
            except Exception:
                return "not told"
        return "not told"

    @app.post("/api/privacy/delete-phone")
    async def api_delete_phone(body: PhoneDeletion, request: Request):
        """DSAR: everything stored for one phone number. Admins only. Without confirm it only reports what would go."""
        if not is_admin(request):
            raise HTTPException(403, "Only admins may delete a caller's data")
        live_calls = {call_id for call_id, session in live.items() if not session.ended}
        try:
            report = await asyncio.to_thread(privacy.delete_phone, store, settings.data_dir, body.phone,
                                             confirm=body.confirm, skip_calls=live_calls)
        except ValueError as problem:
            raise HTTPException(422, str(problem)) from None
        if report["deleted"]:
            events.publish("order", deleted=True)   # screens refresh
        return report

    @app.post("/api/orders/{number}/decision")
    async def api_order_decision(number: int, body: Decision, request: Request):
        """Staff accept or reject an order the agent held for a callback (too big to confirm on its own); the caller
        is told the decision."""
        if body.decision not in ("accept", "reject"):
            raise HTTPException(422, "Decision must be accept or reject")
        accepted = body.decision == "accept"
        quote = menu.restaurant.hours.quote(now(), menu.restaurant.pickup_minutes) if menu.restaurant.hours else None
        pickup = quote.pickup if quote and quote.pickup else now() + timedelta(minutes=menu.restaurant.pickup_minutes)
        order = store.decide_held_order(number, accepted, pickup.isoformat(timespec="minutes"))
        if not order:
            raise HTTPException(409, "This order is not waiting for staff")
        told = await tell_caller(order, accepted)
        store.add_turn(order["call_id"], 0, "system",
                       f"Staff {request.state.user} {'accepted' if accepted else 'rejected'} order {number}; caller told: {told}",
                       order["language"])
        events.publish("order", order=order, decided_by=request.state.user)
        return {**order, "caller_told": told}

    @app.post("/api/orders/{number}/state")
    def api_order_state(number: int, body: OrderState):
        if body.state not in ORDER_STATES:
            raise HTTPException(422, f"State must be one of {', '.join(ORDER_STATES)}")
        current = store.order(number)
        if current and (current["state"] == "callback" or body.state in ("callback", "rejected")):
            raise HTTPException(409, "Orders waiting for staff are accepted or rejected, see /decision")
        order = store.set_order_state(number, body.state)
        if not order:
            raise HTTPException(404, "No such order")
        events.publish("order", order=order)
        return order

    @app.get("/api/menu")
    def api_menu(request: Request):
        language = staff_language(request)
        return {
            "restaurant": {"name": menu.restaurant.name, "city": menu.restaurant.city,
                           "address": menu.restaurant.address,
                           "facts": menu.restaurant.facts.get(language) or menu.restaurant.facts["en"],
                           "pickup_minutes": menu.restaurant.pickup_minutes, "currency": menu.locale.currency,
                           "languages": menu.languages},
            "items": [{"id": i.id, "number": i.number, "sold_out": i.sold_out, "category": i.category,
                       "names": i.names, "price": i.price and str(i.price),
                       "sizes": {k: str(v) for k, v in i.sizes.items()},
                       "modifiers": [{"name": menu.modifiers[m].names.get(language) or menu.modifiers[m].names["en"],
                                      "price": str(menu.modifiers[m].price)}
                                     for m in i.modifiers]} for i in menu.items.values()],
        }

    @app.get("/api/events")
    async def api_events(request: Request):
        async def stream():
            yield "retry: 3000\n\n"
            queue = events.open()
            try:
                while not await request.is_disconnected():
                    try:
                        message = await asyncio.wait_for(queue.get(), timeout=15)
                    except TimeoutError:
                        yield ": keep-alive\n\n"
                        continue
                    yield events.sse(message)
            finally:
                events.close(queue)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    install_voice_routes(app)
    return app


def app_from_env() -> FastAPI:
    settings = Settings.from_env()
    logs.configure(settings)   # production: INFO, with phone numbers and names redacted
    return create_app(settings)
