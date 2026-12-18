from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class Booking(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    guest: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    nights: int = Field(ge=1, le=365)
