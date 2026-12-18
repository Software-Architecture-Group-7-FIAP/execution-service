from fastapi import APIRouter, Depends, Response, status

from execution_service.api.deps import Products, require_admin
from execution_service.api.schemas import ProductIn, ProductOut, ProductUpdate, RestockIn

router = APIRouter(prefix="/products", tags=["inventory"], dependencies=[Depends(require_admin)])


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(body: ProductIn, products: Products) -> ProductOut:
    product = products.create(
        name=body.name,
        sku=body.sku,
        unit_price=body.unit_price,
        initial_quantity=body.initial_quantity,
        description=body.description,
    )
    return ProductOut.model_validate(product)


@router.get("", response_model=list[ProductOut])
def list_products(products: Products) -> list[ProductOut]:
    return [ProductOut.model_validate(product) for product in products.list()]


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: str, products: Products) -> ProductOut:
    return ProductOut.model_validate(products.get(product_id))


@router.put("/{product_id}", response_model=ProductOut)
def update_product(product_id: str, body: ProductUpdate, products: Products) -> ProductOut:
    product = products.update(
        product_id, name=body.name, unit_price=body.unit_price, description=body.description
    )
    return ProductOut.model_validate(product)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: str, products: Products) -> Response:
    products.delete(product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{product_id}/restock", response_model=ProductOut)
def restock_product(product_id: str, body: RestockIn, products: Products) -> ProductOut:
    return ProductOut.model_validate(products.restock(product_id, body.quantity))
