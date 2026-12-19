from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import (
    initialize_database,
    shutdown_database,
    get_database_session,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manage ACSIP application startup and shutdown.
    """

    initialize_database()

    try:
        yield
    finally:
        shutdown_database()


app = FastAPI(
    title="ACSIP API",
    description="Autonomous Cricket Surface Intelligence Platform",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health_check(
    session: Session = Depends(get_database_session),
):
    """
    Check application and database availability.
    """

    try:
        session.execute(text("SELECT 1"))

        return {
            "status": "healthy",
            "application": "ACSIP",
            "database": "connected",
        }

    except Exception:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "unhealthy",
                "database": "unavailable",
            },
        )