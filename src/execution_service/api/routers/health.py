"""Health sem tocar o DynamoDB: probe frequente nao gera custo nem depende da AWS."""

from fastapi import APIRouter, Depends

from execution_service import telemetry

router = APIRouter(prefix="/health", tags=["health"], dependencies=[Depends(telemetry.ignore)])


@router.get("/live")
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def readiness() -> dict[str, str]:
    return {"status": "ok"}
