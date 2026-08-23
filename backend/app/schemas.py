from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, date

class UserBase(BaseModel):
    email: str
    name: str

    class Config:
        from_attributes = True

class UserCreate(UserBase):
    id: Optional[str] = None

class UserResponse(UserBase):
    id: str

    class Config:
        from_attributes = True

class RoomBase(BaseModel):
    id: str
    name: str
    capacity: int
    location: Optional[str] = None
    timezone: Optional[str] = "UTC"

    class Config:
        from_attributes = True

class RoomCreate(RoomBase):
    pass

class RoomResponse(BaseModel):
    id: str
    name: str
    capacity: int
    location: Optional[str] = None

    class Config:
        from_attributes = True

class SingleBookingRequest(BaseModel):
    room_id: str
    user: str
    start_time: str
    end_time: str
    timezone: Optional[str] = None

class RecurringBookingRequest(BaseModel):
    room_id: str
    user: str
    start_time: str
    end_time: str
    weekly_repeat: bool = True
    repeat_until: str # YYYY-MM-DD
    timezone: Optional[str] = None

class BookingResponse(BaseModel):
    id: str
    room_id: str
    user: str
    start_time: str
    end_time: str
    status: str
    series_id: Optional[str] = None
    timezone: Optional[str] = None

    class Config:
        from_attributes = True

class RecurringBookingResponse(BaseModel):
    series_id: str
    created_count: int
    skipped_count: int
    occurrences: List[BookingResponse]
