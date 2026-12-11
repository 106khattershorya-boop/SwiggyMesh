"""GET /restaurants/{restaurant_id}/menu — powers the 'View menu' screen."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.errors import not_found
from app.models.schemas import MenuItemOut, RestaurantMenuOut
from app.services.proposal_generator import _RIDE_MIN, ProposalGenerator, get_generator

router = APIRouter()


@router.get("/restaurants/{restaurant_id}/menu", response_model=RestaurantMenuOut)
async def restaurant_menu(
    restaurant_id: str, gen: ProposalGenerator = Depends(get_generator),
) -> RestaurantMenuOut:
    """The restaurant's menu as the proposal solver sees it (name, price, diet)."""
    menu = await gen.get_menu(restaurant_id)
    if menu is None:
        raise not_found("restaurant", restaurant_id)
    return RestaurantMenuOut(
        restaurant_id=menu.restaurant_id,
        name=menu.restaurant_name,
        cuisine=menu.cuisine,
        is_veg=menu.is_veg,
        price_for_two=menu.price_for_two,
        prep_time_min=menu.prep_time_min,
        eta_min=menu.prep_time_min + _RIDE_MIN,
        tags=list(menu.tags),
        items=[MenuItemOut(item_id=i.item_id, name=i.name, price=i.price, diet=i.diet) for i in menu.items],
    )
