from pydantic import BaseModel, ConfigDict


class VehicleCard(BaseModel):
    """Карточка ТС из `vehicles.json`."""

    model_config = ConfigDict(extra="ignore")

    vehicle_id: str
    garage_no: str
    make: str
    model: str | None  # у части ТС в файле null
    vehicle_type: str
    engine_model: str
    fuel: str
