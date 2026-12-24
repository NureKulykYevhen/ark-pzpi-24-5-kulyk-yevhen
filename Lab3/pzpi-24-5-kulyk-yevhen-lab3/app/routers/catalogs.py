"""Маршрути тарифів і довідника приладів, доступні всім користувачам."""

from fastapi import APIRouter

from app.dependencies import CurrentUser, Database
from app.models import ApplianceType, Tariff
from app.schemas.administration import ApplianceTypeRead, TariffRead
from app.services import catalogs

router = APIRouter(tags=["Довідники"])


@router.get("/tariffs", response_model=list[TariffRead], summary="Переглянути тарифи")
def list_tariffs(user: CurrentUser, db: Database) -> list[Tariff]:
    return catalogs.list_tariffs(db)


@router.get(
    "/appliance-types",
    response_model=list[ApplianceTypeRead],
    summary="Переглянути довідник приладів",
)
def list_appliance_types(user: CurrentUser, db: Database) -> list[ApplianceType]:
    return catalogs.list_appliance_types(db)
