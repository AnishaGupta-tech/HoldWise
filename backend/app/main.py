"""HTTP API."""

import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from app.auth import RANK, SESSION_SECONDS, Locked, Role, User, UserStore
from app.engine import Engine, ModelEngine, SampleEngine, Unavailable
from app.ledger import DecisionLedger
from app.models import (
    Allocation,
    AllocationRequest,
    DecisionAction,
    DecisionRecord,
    DecisionRequest,
    DirectCandidates,
    Explanation,
    FareOutlook,
    Ingest,
    Ledger,
    LoginRequest,
    Monitor,
    NegotiationBrief,
    OfferComparison,
    OfferEvaluation,
    OfferRequest,
    OffersRequest,
    OpportunityMap,
    Pledges,
    Portfolio,
    PositionDetail,
    Pricing,
    Product,
    Rebuild,
    ReleaseAdvice,
    Replan,
    RiskEvents,
    Sensitivity,
    SignupRequest,
    StressRequest,
    StressResult,
    TermValue,
    TrackRecord,
    UploadedDatasets,
    Verdict,
)
from app.reports import REPORTS, ModelLab, Replay, model_lab, replay

ROOT = Path(__file__).resolve().parents[2]
COOKIE = "session"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
CHUNK = 1024 * 1024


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

    def found(value, what: str = "position"):
        if value is None:
            raise HTTPException(404, f"Unknown {what}")
        return value

    @app.exception_handler(Unavailable)
    async def unavailable(_request: Request, exc: Unavailable) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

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
        start_session(response, token)
        return user

    def start_session(response: Response, token: str) -> None:
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            secure=os.getenv("COOKIE_SECURE") == "1",
        )

    @app.post("/api/signup", operation_id="signup", status_code=201)
    def signup(body: SignupRequest, response: Response) -> User:
        """Self-service accounts for testing the prototype. SIGNUP=0 turns this off."""
        if os.getenv("SIGNUP", "1") == "0":
            raise HTTPException(403, "Account creation is turned off. Ask an admin for an account")
        name = body.name.strip()
        try:
            users.create(name, Role(body.role), body.password)
        except ValueError as problem:
            raise HTTPException(409 if "taken" in str(problem) else 422, str(problem)) from None
        start_session(response, users.issue(name))
        return User(name=name, role=Role(body.role))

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

    @app.get(
        "/api/reports/{name}",
        operation_id="getReportNote",
        dependencies=read,
        response_class=PlainTextResponse,
    )
    def report_note(name: str) -> str:
        """A written note from ml/reports (Markdown), e.g. synthetic_assumptions.md."""
        if not re.fullmatch(r"[a-z0-9_]{1,80}\.md", name) or not (REPORTS / name).is_file():
            raise HTTPException(404, "Unknown report")
        return (REPORTS / name).read_text()

    @app.post(
        "/api/allocations",
        operation_id="createAllocation",
        dependencies=[Depends(at_least(Role.buyer))],
    )
    def allocate(request: AllocationRequest) -> Allocation:
        return engine.allocate(request.budget)

    @app.post("/api/stress", operation_id="stressTest", dependencies=read)
    def stress(request: StressRequest) -> StressResult:
        if request.ends_on < request.starts_on:
            raise HTTPException(422, "The event must end on or after its first day")
        return engine.stress(request)

    @app.get("/api/positions/{position_id}/terms", operation_id="getTerms", dependencies=read)
    def terms(position_id: str) -> TermValue:
        return found(engine.term_value(position_id))

    @app.get(
        "/api/positions/{position_id}/negotiation",
        operation_id="getNegotiation",
        dependencies=read,
    )
    def negotiation(position_id: str) -> NegotiationBrief:
        return found(engine.negotiation(position_id))

    @app.post("/api/offers/evaluate", operation_id="evaluateOffer", dependencies=read)
    def evaluate_offer(request: OfferRequest) -> OfferEvaluation:
        """Score a supplier's offer against free sale and the current plan. Changes nothing."""
        return engine.evaluate_offer(request)

    @app.post("/api/offers/compare", operation_id="compareOffers", dependencies=read)
    def compare_offers(request: OffersRequest) -> OfferComparison:
        """Score up to 12 offers and pick the best set within budget and risk limit."""
        return engine.evaluate_offers(request.offers)

    @app.get(
        "/api/positions/{position_id}/release-advice",
        operation_id="getReleaseAdvice",
        dependencies=read,
    )
    def release_advice(position_id: str) -> ReleaseAdvice:
        return found(engine.release_advice(position_id))

    @app.get(
        "/api/positions/{position_id}/explanation",
        operation_id="getExplanation",
        dependencies=read,
    )
    def explanation(position_id: str) -> Explanation:
        return found(engine.explain(position_id))

    @app.get("/api/direct-contracts", operation_id="getDirectContracts", dependencies=read)
    def direct_contracts() -> DirectCandidates:
        return engine.direct_contract_candidates()

    @app.get("/api/sensitivity", operation_id="getSensitivity", dependencies=read)
    def sensitivity(position_id: str | None = None) -> Sensitivity:
        return engine.sensitivity(position_id)

    @app.get("/api/risk-events", operation_id="getRiskEvents", dependencies=read)
    def risk_events() -> RiskEvents:
        return engine.risk_events()

    @app.get("/api/fares/{route}", operation_id="getFareOutlook", dependencies=read)
    def fare_outlook(route: str) -> FareOutlook:
        return engine.fare_outlook(route)

    @app.get("/api/track-record", operation_id="getTrackRecord", dependencies=read)
    def track_record() -> TrackRecord:
        return engine.track_record()

    @app.get("/api/replan", operation_id="getReplan", dependencies=read)
    def replan() -> Replan:
        return engine.replan()

    @app.get("/api/pledges", operation_id="getPledges", dependencies=read)
    def pledges() -> Pledges:
        return engine.pledges()

    @app.get("/api/positions/{position_id}/pricing", operation_id="getPricing", dependencies=read)
    def pricing(position_id: str) -> Pricing:
        return found(engine.pricing(position_id))

    @app.get("/api/monitor", operation_id="getMonitor", dependencies=read)
    def monitor() -> Monitor:
        return engine.monitor()

    @app.get("/api/datasets", operation_id="getDatasets", dependencies=read)
    def datasets() -> UploadedDatasets:
        return UploadedDatasets(kinds=engine.upload_kinds(), datasets=engine.datasets())

    @app.post(
        "/api/datasets",
        operation_id="uploadDataset",
        dependencies=[Depends(at_least(Role.buyer))],
    )
    def upload(
        request: Request,
        file: Annotated[UploadFile, File(description="CSV or Parquet, at most 50 MB")],
        kind: Annotated[str, Form(description="Canonical table name, e.g. bookings")],
        dataset_id: Annotated[str | None, Form(pattern=r"^[A-Za-z0-9_-]{1,64}$")] = None,
    ) -> Ingest:
        declared = int(request.headers.get("content-length") or 0)
        if declared > MAX_UPLOAD_BYTES + CHUNK or (file.size or 0) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "The file is larger than 50 MB")
        if kind not in engine.upload_kinds():
            raise HTTPException(422, f"Unknown table {kind!r}")
        name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename or "upload").name)[-100:]
        with tempfile.TemporaryDirectory() as scratch:
            target = Path(scratch) / (name.lstrip(".") or "upload")
            size = 0
            with target.open("wb") as out:
                while chunk := file.file.read(CHUNK):
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(413, "The file is larger than 50 MB")
                    out.write(chunk)
            return engine.ingest(str(target), kind, dataset_id)

    @app.post(
        "/api/datasets/{dataset_id}/rebuild",
        operation_id="rebuildDataset",
        dependencies=[Depends(at_least(Role.approver))],
    )
    def rebuild(dataset_id: str) -> Rebuild:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", dataset_id):
            raise HTTPException(404, "Unknown dataset")
        if dataset_id not in {d.dataset_id for d in engine.datasets()}:
            raise HTTPException(404, "Unknown dataset")
        return engine.rebuild(dataset_id)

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
