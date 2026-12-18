from fastapi import APIRouter, Depends, Response, status

from execution_service.api.deps import Catalog, require_admin
from execution_service.api.schemas import ServiceIn, ServiceOut, ServiceUpdate

router = APIRouter(prefix="/services", tags=["catalog"], dependencies=[Depends(require_admin)])


@router.post("", response_model=ServiceOut, status_code=status.HTTP_201_CREATED)
def create_service(body: ServiceIn, catalog: Catalog) -> ServiceOut:
    service = catalog.create(
        name=body.name,
        base_price=body.base_price,
        estimated_hours=body.estimated_hours,
        description=body.description,
        product_lines=[line.to_domain() for line in body.product_lines],
    )
    return ServiceOut.model_validate(service)


@router.get("", response_model=list[ServiceOut])
def list_services(catalog: Catalog) -> list[ServiceOut]:
    return [ServiceOut.model_validate(service) for service in catalog.list()]


@router.get("/{service_id}", response_model=ServiceOut)
def get_service(service_id: str, catalog: Catalog) -> ServiceOut:
    return ServiceOut.model_validate(catalog.get(service_id))


@router.put("/{service_id}", response_model=ServiceOut)
def update_service(service_id: str, body: ServiceUpdate, catalog: Catalog) -> ServiceOut:
    lines = body.product_lines
    service = catalog.update(
        service_id,
        name=body.name,
        base_price=body.base_price,
        estimated_hours=body.estimated_hours,
        description=body.description,
        product_lines=[line.to_domain() for line in lines] if lines is not None else None,
    )
    return ServiceOut.model_validate(service)


@router.delete("/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_service(service_id: str, catalog: Catalog) -> Response:
    catalog.delete(service_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
