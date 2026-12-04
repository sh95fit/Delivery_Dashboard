from datetime import datetime
from pydantic import BaseModel


class LineupQty(BaseModel):
    name: str
    qty: int
    amount: int | None = None
    internal_qty: int = 0


class ManagerDelivery(BaseModel):
    manager_id: int | None
    manager_name: str | None
    color: str | None
    stops: int
    lunch_stops: int = 0     # [D2-a] 중식 배송 건
    dinner_stops: int = 0    # [D2-a] 석식 배송 건
    meals: int
    accounts: int
    net_revenue: int
    gross_revenue: int = 0
    refund_amount: int = 0
    lunch_meals: int = 0
    dinner_meals: int = 0
    web_qty: int = 0
    admin_qty: int = 0
    app_qty: int = 0
    app_pending_qty: int = 0
    internal_stops: int = 0
    internal_meals: int = 0
    internal_gross: int = 0
    internal_refund: int = 0
    internal_net: int = 0
    cancel_stops: int = 0       # [S3-P2f] 배송 취소
    cancel_meals: int = 0
    cancel_loss: int = 0
    lineups: dict[str, LineupQty]


class StopPoint(BaseModel):
    delivery_id: str
    meal: str = "lunch"      # [D2-a] 배송 건 식사 (lunch/dinner)
    address_id: int | None
    address_name: str | None
    detail_address: str | None = None
    latitude: float | None
    longitude: float | None
    has_coord: bool = True
    delivery_hour_raw: str | None = None
    delivery_time: str | None = None
    manager_id: int | None
    manager_name: str | None
    manager_color: str | None
    delivered_at: datetime | None = None    
    seq: int | None = None
    accounts: int
    meals: int
    lunch_meals: int = 0
    dinner_meals: int = 0
    app_qty: int = 0
    app_pending_qty: int = 0
    net_revenue: int = 0
    is_internal: bool = False
    cancelled: bool = False     # [S3-P2f]
    cancel_loss: int = 0    
    internal_meals: int = 0
    internal_net: int = 0
    lineups: dict[str, LineupQty]


class LineupMetaOut(BaseModel):
    id: str
    meal: str
    label: str
    group: str = ""          # [D2-c12]
    group_label: str = ""    


class DeliveryDayResponse(BaseModel):
    date: str
    source: str
    mode: str | None = None
    estimated: bool = False
    cutoff_at: str | None = None
    summary: dict
    managers: list[ManagerDelivery]
    unassigned: dict
    stops: list[StopPoint]
    by_lineup: dict = {}
    lineup_meta: list[LineupMetaOut] = []    
    managers_by_meal: dict = {}     # [D2-c11] {"lunch": [...], "dinner": [...]} 배송 건 식사 기준
    by_lineup_by_meal: dict = {}    
    warnings: dict = {}
    internal: dict = {}
