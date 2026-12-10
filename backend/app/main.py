from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models.entities import Project, User
from app.services.storage import get_storage


def bootstrap_initial_data() -> None:
    """
    Garante tabelas existentes, diretórios de storage inicializados e conta
    administrativa inicial criada a partir das variáveis de ambiente (.env).
    """
    settings = get_settings()
    Base.metadata.create_all(bind=engine)
    get_storage()

    with SessionLocal() as db:
        admin_email = settings.ADMIN_EMAIL.strip().lower()
        existing_admin = db.query(User).filter(User.email == admin_email).first()
        if existing_admin is None:
            admin_user = User(
                email=admin_email,
                hashed_password=hash_password(settings.ADMIN_PASSWORD),
                role="admin",
                is_active=True,
            )
            db.add(admin_user)
            db.flush()

            default_project = Project(
                name="Oficina Escolar — Desenho Vivo AR",
                description="Projeto educacional padrão do MVP gratuito.",
                school_class="Turma Piloto",
                access_code="AULA2026",
                owner_id=admin_user.id,
                retention_days=settings.DEFAULT_DRAWING_RETENTION_DAYS,
                external_ai_allowed=False,
                allowed_providers=["manual_glb"],
            )
            db.add(default_project)
            db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    bootstrap_initial_data()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.APP_NAME,
        description="API Educacional de Realidade Aumentada para Personagens Desenhados à Mão",
        version="1.0.0-mvp",
        lifespan=lifespan,
    )

    lan_origin_regex = (
        r"^https?://(localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|"
        r"172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?$"
        if settings.APP_ENV == "development"
        else None
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_origin_regex=lan_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router, prefix=settings.API_V1_PREFIX)
    return application


app = create_app()
