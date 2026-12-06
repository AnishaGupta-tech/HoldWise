"""HTTP API."""

import os
import threading
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse

from app.auth import RANK, SESSION_SECONDS, Locked, Role, User, UserStore
from app.engine import Engine, ModelEngine, SampleEngine
from app.ledger import DecisionLedger
from app.models import (
    Allocation,
    AllocationRequest,
    DecisionAction,
    DecisionRecord,
    DecisionRequest,
    Ledger,
    LoginRequest,
    OpportunityMap,
    Portfolio,
    PositionDetail,
    Product,
    Verdict,
)
from app.reports import ModelLab, Replay, model_lab, replay

ROOT = Path(__file__).resolve().parents[2]
COOKIE = "session"


def database_path(variable: str, filename: str) -> Path:
    return Path(os.getenv(variable, ROOT / "data" / "processed" / filename))


def _token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE)


def create_app(
    engine: Engine | None = None,
    ledger_path: Path | None = None,
    users_path: Path | None = None,
    web_dir: Path | None = None,
) -> FastAPI:
    if engine is None:
        if os.getenv("ENGINE") == "model":
            engine = ModelEngine()
            threading.Thread(target=engine.warm_up, daemon=True).start()
        else:
            engine = SampleEngine()
    ledger = DecisionLedger(ledger_path or database_path("LEDGER_PATH", "ledger.sqlite"))
    users = UserStore(users_path or database_path("USERS_PATH", "users.sqlite"))
    if demo := os.getenv("DEMO_PASSWORD"):
        for role in Role:
            users.save(role.value, role, demo)
    app = FastAPI(title="Inventory Desk API", version="0.2.0")
    app.state.users = users

    def current(request: Request) -> User:
        token = _token(request)
        user = users.resolve(token) if token else None
        if user is None:
            raise HTTPException(401, "Sign in to continue")
        return user

    def at_least(role: Role):
        def check(user: Annotated[User, Depends(current)]) -> User:
            if RANK[user.role] < RANK[role]:
                raise HTTPException(403, f"This needs the {role.value} role")
            return user

        return check

    read = [Depends(at_least(Role.viewer))]
    Signed = Annotated[User, Depends(current)]
    Approver = Annotated[User, Depends(at_least(Role.approver))]

    def find(position_id: str) -> PositionDetail:
        detail = engine.position(position_id)
        if detail is None:
            raise HTTPException(404, "Unknown position")
        return detail

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/login", operation_id="login")
    def login(body: LoginRequest, request: Request, response: Response) -> User:
        try:
            source = request.client.host if request.client else ""
            result = users.login(body.name, body.password, source)
        except Locked:
            raise HTTPException(429, "Too many failed attempts. Try again later") from None
        if result is None:
            raise HTTPException(401, "Wrong name or password")
        token, user = result
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            secure=os.getenv("COOKIE_SECURE") == "1",
        )
        return user

    @app.post("/api/logout", status_code=204, operation_id="logout")
    def logout(request: Request, response: Response) -> None:
        if token := _token(request):
            users.revoke(token)
        response.delete_cookie(COOKIE)

    @app.get("/api/me", operation_id="getMe")
    def me(user: Signed) -> User:
        return user

    @app.get("/api/portfolio", operation_id="getPortfolio", dependencies=read)
    def portfolio() -> Portfolio:
        return engine.portfolio()

    @app.get("/api/positions/{position_id}", operation_id="getPosition", dependencies=read)
    def position(position_id: str) -> PositionDetail:
        return find(position_id)

    @app.get("/api/opportunities", operation_id="getOpportunities", dependencies=read)
    def opportunities(product: Product = Product.hotel) -> OpportunityMap:
        return engine.opportunities(product)

    @app.get("/api/replay", operation_id="getReplay", dependencies=read)
    def season_replay() -> Replay:
        try:
            return replay()
        except LookupError:
            raise HTTPException(404, "No back-test report found. Run the back-test first") from None

    @app.get("/api/models", operation_id="getModels", dependencies=read)
    def models() -> ModelLab:
        try:
            return model_lab()
        except LookupError:
            raise HTTPException(404, "No benchmark reports found. Run the benchmarks first") from None

    @app.post(
        "/api/allocations",
        operation_id="createAllocation",
        dependencies=[Depends(at_least(Role.buyer))],
    )
    def allocate(request: AllocationRequest) -> Allocation:
        return engine.allocate(request.budget)

    @app.post("/api/positions/{position_id}/decisions", status_code=201, operation_id="decide")
    def decide(
        position_id: str,
        request: DecisionRequest,
        user: Approver,
    ) -> DecisionRecord:
        detail = find(position_id)
        abstained = detail.position.verdict is Verdict.abstain
        if abstained and request.action is DecisionAction.approve:
            raise HTTPException(422, "There is no recommendation to approve")
        return ledger.append(detail, request, user.name)

    @app.get("/api/decisions", operation_id="getLedger", dependencies=read)
    def decisions() -> Ledger:
        return ledger.read()

    web = web_dir or Path(os.getenv("WEB_DIR", ROOT / "frontend" / "dist"))
    if (web / "index.html").is_file():
        base = web.resolve()

        @app.get("/{path:path}", include_in_schema=False)
        def site(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise HTTPException(404, "Not found")
            target = (base / path).resolve()
            if target.is_relative_to(base) and target.is_file():
                return FileResponse(target)
            return FileResponse(base / "index.html")

    return app


app = create_app()
