from pydantic import BaseModel, ConfigDict
from typing import Optional, List

class UserBase(BaseModel):
    email: str
    name: str

    model_config = ConfigDict(from_attributes=True)

class UserCreate(UserBase):
    id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, extra="forbid")

class UserResponse(UserBase):
    id: str

    model_config = ConfigDict(from_attributes=True)

class RoomBase(BaseModel):
    id: Optional[int] = None
    name: str
    capacity: int
    location: Optional[str] = None
    timezone: Optional[str] = "UTC"

    model_config = ConfigDict(from_attributes=True)

class RoomCreate(RoomBase):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

class RoomResponse(BaseModel):
    id: int
    name: str
    capacity: int

    model_config = ConfigDict(from_attributes=True)

class SingleBookingRequest(BaseModel):
    room_id: int
    user: str
    start_time: str
    end_time: str
    timezone: Optional[str] = None

    model_config = ConfigDict(extra="forbid")

class RecurringBookingRequest(BaseModel):
    room_id: int
    user: str
    start_time: str
    end_time: str
    weekly_repeat: bool = True
    repeat_until: str # YYYY-MM-DD
    timezone: Optional[str] = None

    model_config = ConfigDict(extra="forbid")

class BookingResponse(BaseModel):
    id: str
    room_id: int
    user: str
    start_time: str
    end_time: str
    status: str
    series_id: Optional[str] = None
    timezone: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class RecurringBookingResponse(BaseModel):
    series_id: str
    created_count: int
    skipped_count: int
    occurrences: List[BookingResponse]

