import csv
import io
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import joinedload
from strawberry.fastapi import GraphQLRouter

from . import models as m
from .api.schema import Context, build_schema
from .auth import Viewer, issue_token, verify_password, viewer_from_token
from .config import Settings
from .db import make_engine, make_sessionmaker


def create_app(settings: Settings | None = None, **engine_kw) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url, **engine_kw)
    sm = make_sessionmaker(engine)
    app = FastAPI(title="borderless", version="0.1.0")
    app.state.engine, app.state.settings = engine, settings

    def get_viewer(request: Request) -> Viewer | None:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        return viewer_from_token(token, settings.jwt_secret) if scheme.lower() == "bearer" else None

    async def get_context(viewer: Annotated[Viewer | None, Depends(get_viewer)]) -> Context:
        return Context(viewer, sm, settings)

    app.include_router(GraphQLRouter(build_schema(settings), context_getter=get_context), prefix="/graphql")

    # ---------- REST ----------

    @app.get("/health")
    async def health():
        async with sm() as s:
            await s.execute(text("select 1"))
        return {"status": "ok"}

    class LoginIn(BaseModel):
        email: str
        password: str

    @app.post("/auth/login")
    async def login(body: LoginIn):
        async with sm() as s:
            user = await s.scalar(select(m.User).where(m.User.email == body.email.strip().lower()))
        if user is None or not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "invalid email or password")
        return {"access_token": issue_token(user, settings.jwt_secret), "token_type": "bearer", "role": user.role}

    @app.get("/payroll-runs/{run_id}/payslips.csv")
    async def payslips_csv(run_id: int, viewer: Annotated[Viewer | None, Depends(get_viewer)]):
        if viewer is None:
            raise HTTPException(401, "sign in required")
        if not viewer.is_admin:
            raise HTTPException(403, "company admin role required")
        async with sm() as s:
            run = await s.get(m.PayrollRun, run_id)
            if run is None or run.company_id != viewer.company_id:
                raise HTTPException(404, "payroll run not found")
            rows = (
                await s.execute(
                    select(m.Payslip, m.Employee)
                    .join(m.Employee, m.Employee.id == m.Payslip.employee_id)
                    .options(joinedload(m.Payslip.run))
                    .where(m.Payslip.payroll_run_id == run_id)
                    .order_by(m.Employee.full_name, m.Employee.id)
                )
            ).all()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["employee_id", "full_name", "period", "currency", "gross", "employer_tax", "income_tax", "net"])
        for p, e in rows:
            w.writerow([e.id, e.full_name, run.period.isoformat(), run.currency, p.gross, p.employer_tax,
                        p.income_tax, p.net])  # fmt: skip
        name = f"payslips-{run.country_code}-{run.period:%Y-%m}.csv"
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    return app
