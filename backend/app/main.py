import uuid
from datetime import datetime, date
from fastapi import FastAPI, APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import List


from app.database import get_db
from app.models import Room, Booking, BookingStatus, User, RecurringSeries
from app.schemas import (
    SingleBookingRequest,
    RecurringBookingRequest,
    BookingResponse,
    RecurringBookingResponse,
    RoomResponse,
    UserCreate,
    UserResponse
)
from app.utils.timezone import parse_iso_datetime, format_iso_datetime, generate_wall_clock_occurrences
from app.modules.conflicts.service import check_booking_conflict

from app.database import engine, Base

# Ensure all database tables exist
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="RoomLoop API",
    description="Internal Meeting-Room Booking System API",
    version="1.0.0"
)

from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

router = APIRouter()

@router.get("/users", response_model=List[UserResponse])
def get_users(db: Session = Depends(get_db)):
    """
    Get list of all users.
    """
    return db.query(User).all()

@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(req: UserCreate, db: Session = Depends(get_db)):
    """
    Create a new user.
    """
    existing = db.query(User).filter(User.email == req.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="User with this email already exists")

    user_obj = User(
        id=req.id or str(uuid.uuid4()),
        email=req.email,
        name=req.name
    )
    db.add(user_obj)
    db.commit()
    db.refresh(user_obj)
    return user_obj

@router.get("/rooms", response_model=List[RoomResponse])
def get_rooms(db: Session = Depends(get_db)):
    """
    Existing system compatibility C2: GET /rooms
    Must return list of rooms with id, name, capacity, location.
    """
    rooms = db.query(Room).all()
    return rooms

@router.get("/bookings", response_model=List[BookingResponse])
def get_bookings(room_id: str | None = None, db: Session = Depends(get_db)):
    stmt = select(Booking)
    if room_id:
        stmt = stmt.where(Booking.room_id == room_id)
    bookings = db.scalars(stmt).all()
    
    res = []
    for b in bookings:
        res.append(BookingResponse(
            id=str(b.id),
            room_id=str(b.room_id),
            user=str(b.user),
            start_time=format_iso_datetime(b.start_time),
            end_time=format_iso_datetime(b.end_time),
            status=str(b.status),
            series_id=str(b.series_id) if b.series_id else None,
            timezone=str(b.timezone) if b.timezone else None
        ))
    return res

@router.post("/bookings", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
def create_single_booking(req: SingleBookingRequest, db: Session = Depends(get_db)):
    """
    Creates a single booking.
    Checks room existence and conflict rule R4 / R5.
    """
    room = db.query(Room).filter(Room.id == req.room_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    try:
        start_dt = parse_iso_datetime(req.start_time)
        end_dt = parse_iso_datetime(req.end_time)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid ISO timestamp format")

    if end_dt <= start_dt:
        raise HTTPException(status_code=400, detail="End time must be after start time")

    if check_booking_conflict(db, req.room_id, start_dt, end_dt):
        raise HTTPException(status_code=409, detail="Booking conflict: Room is already booked for this timeframe")

    tz_name = req.timezone or room.timezone or "UTC"
    booking = Booking(
        id=str(uuid.uuid4()),
        room_id=req.room_id,
        user=req.user,
        start_time=start_dt,
        end_time=end_dt,
        status=BookingStatus.CONFIRMED.value,
        series_id=None,
        timezone=tz_name
    )

    db.add(booking)
    db.commit()
    db.refresh(booking)

    return BookingResponse(
        id=str(booking.id),
        room_id=str(booking.room_id),
        user=str(booking.user),
        start_time=format_iso_datetime(booking.start_time),
        end_time=format_iso_datetime(booking.end_time),
        status=str(booking.status),
        series_id=str(booking.series_id) if booking.series_id else None,
        timezone=str(booking.timezone) if booking.timezone else None
    )

@router.post("/bookings/recurring", response_model=RecurringBookingResponse, status_code=status.HTTP_201_CREATED)
def create_recurring_booking(req: RecurringBookingRequest, db: Session = Depends(get_db)):
    """
    Creates a recurring booking series:
    - Generates all occurrences upfront until repeat_until.
    - Preserves wall-clock time in requested/room timezone across DST boundaries.
    - Skips conflicting occurrences (R1 + skip conflict logic).
    - Transactional creation.
    """
    room = db.query(Room).filter(Room.id == req.room_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    try:
        start_dt = parse_iso_datetime(req.start_time)
        end_dt = parse_iso_datetime(req.end_time)
        repeat_until_date = date.fromisoformat(req.repeat_until)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid timestamp or repeat_until format")

    if end_dt <= start_dt:
        raise HTTPException(status_code=400, detail="End time must be after start time")

    tz_name: str = str(req.timezone or room.timezone or "UTC")
    
    # Generate all candidate wall-clock occurrences
    candidate_occurrences = generate_wall_clock_occurrences(
        start_dt, end_dt, repeat_until_date, tz_name
    )

    series_id = f"series-{uuid.uuid4()}"
    created_bookings = []
    skipped_count = 0

    try:
        series_obj = RecurringSeries(
            id=series_id,
            room_id=req.room_id,
            user=req.user,
            recurrence_rule="WEEKLY" if req.weekly_repeat else "CUSTOM",
            start_date=start_dt,
            end_date=datetime.combine(repeat_until_date, datetime.max.time()),
        )
        db.add(series_obj)
        db.flush()

        for occ_start, occ_end in candidate_occurrences:
            if check_booking_conflict(db, req.room_id, occ_start, occ_end):
                skipped_count += 1
                continue

            b = Booking(
                id=str(uuid.uuid4()),
                room_id=req.room_id,
                user=req.user,
                start_time=occ_start,
                end_time=occ_end,
                status=BookingStatus.CONFIRMED.value,
                series_id=series_id,
                timezone=tz_name
            )
            db.add(b)
            created_bookings.append(b)

        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create recurring series: {str(e)}")

    response_occurrences = []
    for b in created_bookings:
        db.refresh(b)
        response_occurrences.append(BookingResponse(
            id=str(b.id),
            room_id=str(b.room_id),
            user=str(b.user),
            start_time=format_iso_datetime(b.start_time),
            end_time=format_iso_datetime(b.end_time),
            status=str(b.status),
            series_id=str(b.series_id) if b.series_id else None,
            timezone=str(b.timezone) if b.timezone else None
        ))

    return RecurringBookingResponse(
        series_id=series_id,
        created_count=len(created_bookings),
        skipped_count=skipped_count,
        occurrences=response_occurrences
    )

@router.delete("/bookings/{booking_id}", response_model=BookingResponse)
def cancel_booking(booking_id: str, db: Session = Depends(get_db)):
    """
    Cancel a single booking occurrence.
    """
    booking = db.scalar(select(Booking).where(Booking.id == booking_id))
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")

    booking.status = BookingStatus.CANCELLED.value
    db.commit()
    db.refresh(booking)

    return BookingResponse(
        id=str(booking.id),
        room_id=str(booking.room_id),
        user=str(booking.user),
        start_time=format_iso_datetime(booking.start_time),
        end_time=format_iso_datetime(booking.end_time),
        status=str(booking.status),
        series_id=str(booking.series_id) if booking.series_id else None,
        timezone=str(booking.timezone) if booking.timezone else None
    )

@router.delete("/series/{series_id}")
def cancel_recurring_series(
    series_id: str,
    cancel_past: bool = False,
    now_str: str | None = None,
    db: Session = Depends(get_db)
):
    """
    Cancel recurring series:
    - By default, cancels all FUTURE instances (where start_time >= cutoff/now).
    - Keeps past instances intact.
    - If cancel_past=True, cancels all instances in series.
    """
    query = db.query(Booking).filter(Booking.series_id == series_id)
    bookings = query.all()
    if not bookings:
        raise HTTPException(status_code=404, detail="Series not found")

    if now_str:
        cutoff = parse_iso_datetime(now_str)
    else:
        cutoff = datetime.now()

    cancelled_count = 0
    preserved_count = 0

    for b in bookings:
        b_start = b.start_time
        # Make cutoff match naive/aware status
        if b_start.tzinfo is not None and cutoff.tzinfo is None:
            c_dt = cutoff.replace(tzinfo=b_start.tzinfo)
        elif b_start.tzinfo is None and cutoff.tzinfo is not None:
            c_dt = cutoff.replace(tzinfo=None)
        else:
            c_dt = cutoff

        if cancel_past or b_start >= c_dt:
            b.status = BookingStatus.CANCELLED.value
            cancelled_count += 1
        else:
            preserved_count += 1

    db.commit()

    return {
        "message": "Series cancelled successfully",
        "series_id": series_id,
        "cancelled_count": cancelled_count,
        "preserved_count": preserved_count
    }

app.include_router(router)

@app.on_event("startup")
def startup_db():
    Base.metadata.create_all(bind=engine)
    # Seed initial users and rooms if empty
    from app.database import SessionLocal
    db = SessionLocal()
    if db.query(User).count() == 0:
        seed_users = [
            User(id="user-1", email="alice@roomloop.com", name="Alice Smith"),
            User(id="user-2", email="bob@roomloop.com", name="Bob Jones")
        ]
        db.add_all(seed_users)
        db.commit()

    if db.query(Room).count() == 0:
        seed_rooms = [
            Room(id="room-1", name="Denver Boardroom", capacity=12, location="Floor 3 - West", timezone="America/Denver"),
            Room(id="room-2", name="Berlin Sync Hub", capacity=8, location="Floor 2 - East", timezone="Europe/Berlin"),
            Room(id="room-3", name="Quiet Pod Alpha", capacity=4, location="Floor 1 - North", timezone="UTC")
        ]
        db.add_all(seed_rooms)
        db.commit()
    db.close()
