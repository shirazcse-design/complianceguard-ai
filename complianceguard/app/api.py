"""FastAPI backend (Phase 5). Thin HTTP layer over `AppService`.

    uvicorn complianceguard.app.api:app        # local only; needs CG_DEV_AUTH_SECRET in .env

- `Authorization: Bearer <dev token>` is verified on every request (signature, expiry,
  environment); the trusted RequestContext is built server-side from it.
- `POST /drafts/{id}/review` is the **only** way to change review state, and it is separate from
  everything the agent can reach (the agent has no token and no approval tool).
- Errors: 401 unauthenticated, 403 forbidden, 404 not found (also for other tenants' records,
  so existence is not leaked), 409 conflict/illegal transition, 422 invalid input.
"""

# No `from __future__ import annotations`: FastAPI must resolve the locally defined `User`
# dependency alias at runtime.
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from complianceguard.app.auth import DEMO_USERS, AuthError, DemoUser, DevTokenSigner
from complianceguard.app.service import AppService, Conflict, NotFound
from complianceguard.app.store import Store
from complianceguard.config import Settings
from complianceguard.guardrails.approval import IllegalTransitionError
from complianceguard.guardrails.authorization import AuthorizationError
from complianceguard.intake import IntakeError
from complianceguard.schemas.findings import FindingStatus
from complianceguard.schemas.review import ReviewAction


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str


class TicketDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(ACCEPT|DISMISS)$")
    comment: str | None = Field(default=None, max_length=2000)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a tenant_id or role field is rejected
    question: str = Field(min_length=3, max_length=1000)


class AccessDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(REQUEST_REVOCATION|KEEP)$")
    comment: str | None = Field(default=None, max_length=2000)


class OnboardingApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(APPROVE|RETURN)$")
    comment: str | None = Field(default=None, max_length=2000)


class DemoRun(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a tenant_id or role field is rejected
    use_case: str = Field(pattern="^uc[2-7]$")
    case_id: str = Field(min_length=1, max_length=200)
    mode: str = Field(pattern="^(scripted|replay)$")


class SignOff(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(APPROVE|REJECT)$")
    comment: str | None = Field(default=None, max_length=2000)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: ReviewAction
    comment: str | None = Field(default=None, max_length=2000)
    override_status: FindingStatus | None = None


def create_app(settings: Settings | None = None, store: Store | None = None,
               *, seed_demo: bool = False, demo_console: bool = False) -> FastAPI:  # fmt: skip
    """`demo_console` (Phase 16, local only) adds the /demo routes and a scripted UC5 copilot;
    nothing it enables can call a model."""
    settings = settings or Settings()
    signer = DevTokenSigner(settings)  # refuses to start outside dev/test or without a secret
    copilot = None
    if demo_console:
        from complianceguard.evals.uc5_eval import scripted_factory as copilot
    service = AppService(store or Store(settings.cg_app_db_path), copilot_model=copilot)
    if seed_demo:
        service.seed_demo_cases()

    app = FastAPI(title="ComplianceGuard AI (local demo)", version="0.1",
                  docs_url="/docs" if settings.environment == "development" else None)  # fmt: skip
    app.state.service = service

    @app.exception_handler(AuthorizationError)
    async def _forbidden(_: Request, exc: AuthorizationError):
        return JSONResponse(status_code=403, content={"detail": exc.decision.reason})

    @app.exception_handler(NotFound)
    async def _not_found(_: Request, exc: NotFound):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(Conflict)
    async def _conflict(_: Request, exc: Conflict):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(IllegalTransitionError)
    async def _illegal(_: Request, exc: IllegalTransitionError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(IntakeError)
    async def _intake(_: Request, exc: IntakeError):
        return JSONResponse(status_code=422, content={"detail": exc.reasons})

    @app.exception_handler(ValidationError)
    async def _validation(_: Request, exc: ValidationError):
        return JSONResponse(status_code=422, content={"detail": [e["msg"] for e in exc.errors()]})

    def current_user(authorization: Annotated[str | None, Header()] = None) -> DemoUser:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="missing bearer token")
        try:
            return signer.verify(authorization.removeprefix("Bearer ").strip())
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    User = Annotated[DemoUser, Depends(current_user)]

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "environment": settings.environment}

    @app.get("/auth/demo-users")
    def demo_users() -> list[dict[str, str]]:
        return [{"user_id": u.user_id, "display_name": u.display_name, "role": u.role.value,
                 "tenant_id": u.tenant_id} for u in DEMO_USERS.values()]  # fmt: skip

    @app.post("/auth/dev-login")
    def dev_login(body: LoginRequest) -> dict[str, str]:
        try:
            token = signer.issue(body.user_id)
            # "bearer" is the OAuth token-type label, not a credential.
            return {"access_token": token, "token_type": "bearer"}  # nosec B105
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    @app.get("/me")
    def me(user: User) -> dict[str, str]:
        return {"user_id": user.user_id, "role": user.role.value, "tenant_id": user.tenant_id}

    @app.post("/cases", status_code=201)
    def create_case(body: dict[str, Any], user: User) -> dict[str, Any]:
        return service.create_case(user, body)

    @app.get("/cases")
    def list_cases(user: User) -> list[dict[str, Any]]:
        return service.list_cases(user)

    @app.post("/cases/{case_id}/assessments", status_code=201)
    def run_assessment(case_id: str, user: User) -> dict[str, Any]:
        return service.run_assessment(user, case_id)

    @app.get("/cases/{case_id}/drafts")
    def list_drafts(case_id: str, user: User) -> list[dict[str, Any]]:
        return service.list_drafts(user, case_id)

    @app.get("/drafts/{draft_id}")
    def get_draft(draft_id: str, user: User) -> dict[str, Any]:
        return service.get_draft(user, draft_id)

    @app.post("/drafts/{draft_id}/review")
    def review(draft_id: str, body: ReviewRequest, user: User) -> dict[str, Any]:
        return service.review(user, draft_id, body.action, body.comment, body.override_status)

    @app.get("/tickets")
    def list_tickets(user: User) -> list[dict[str, Any]]:
        return service.list_tickets(user)

    @app.post("/tickets/{ticket_id}/decision")
    def decide_ticket(ticket_id: str, body: TicketDecision, user: User) -> dict[str, Any]:
        return service.decide_ticket(user, ticket_id, body.decision, body.comment)

    @app.post("/ask")
    def ask(body: AskRequest, user: User) -> dict[str, Any]:
        return service.ask(user, body.question)

    @app.get("/documents")
    def list_documents(user: User) -> list[dict[str, Any]]:
        return service.list_documents(user)

    @app.post("/documents/{draft_id}/signoff")
    def sign_off(draft_id: str, body: SignOff, user: User) -> dict[str, Any]:
        return service.sign_off_document(user, draft_id, body.decision, body.comment)

    @app.get("/access-reviews")
    def list_access_reviews(user: User) -> list[dict[str, Any]]:
        return service.list_access_reviews(user)

    @app.post("/access-reviews/{review_id}/decision")
    def decide_access_review(review_id: str, body: AccessDecision, user: User) -> dict[str, Any]:
        return service.decide_access_review(user, review_id, body.decision, body.comment)

    @app.get("/onboarding")
    def list_onboarding(user: User) -> list[dict[str, Any]]:
        return service.list_onboarding(user)

    @app.post("/onboarding/{draft_id}/approval")
    def approve_onboarding(draft_id: str, body: OnboardingApproval, user: User) -> dict[str, Any]:
        return service.approve_onboarding(user, draft_id, body.decision, body.comment)

    if demo_console:

        @app.get("/demo/cases")
        def demo_cases(user: User) -> dict[str, Any]:
            return service.demo_catalog(user)

        @app.post("/demo/run")
        def demo_run(body: DemoRun, user: User) -> dict[str, Any]:
            return service.demo_run(user, body.use_case, body.case_id, body.mode)

        @app.get("/demo/uc1-replays")
        def demo_uc1(user: User) -> list[dict[str, Any]]:
            from complianceguard.demo.console import uc1_replays

            return uc1_replays()  # stored synthetic Phase 9 runs; read-only

        @app.get("/demo/uc3")
        def demo_uc3(user: User) -> list[dict[str, Any]]:
            from complianceguard.demo.console import uc3_rows

            return uc3_rows()  # NIST labels, rules computed now, stored LLM predictions

    @app.get("/audit")
    def audit(user: User) -> dict[str, Any]:
        return service.audit_log(user)

    return app


def __getattr__(name: str):
    # `uvicorn complianceguard.app.api:app` builds the app lazily from .env settings, so merely
    # importing this module (tests, tooling) never requires the secret.
    if name == "app":
        return create_app(seed_demo=True)
    raise AttributeError(name)
