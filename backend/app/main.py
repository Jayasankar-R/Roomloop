import uuid
from datetime import datetime, date, timedelta, timezone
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
from app.utils.timezone import parse_iso_datetime, format_iso_datetime, generate_wall_clock_occurrences, validate_timezone, get_zoneinfo
from app.modules.conflicts.service import check_booking_conflict

from app.database import engine, Base
from alembic.config import Config
from alembic import command
import os

# Execute Alembic database migrations on startup
def run_migrations():
    try:
        alembic_cfg_path = os.path.join(os.path.dirname(__file__), "..", "..", "alembic.ini")
        if os.path.exists(alembic_cfg_path):
            alembic_cfg = Config(alembic_cfg_path)
            command.upgrade(alembic_cfg, "head")
        else:
            Base.metadata.create_all(bind=engine)
    except Exception:
        Base.metadata.create_all(bind=engine)

run_migrations()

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
    users = db.query(User).all()
    return users

@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(user_in: UserCreate, db: Session = Depends(get_db)):
    if not user_in.email or not user_in.email.strip():
        raise HTTPException(status_code=400, detail="User email cannot be empty")
    db_user = db.query(User).filter(User.email == user_in.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    user = User(
        id=user_in.id or f"usr-{uuid.uuid4()}",
        email=user_in.email,
        name=user_in.name
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

@router.get("/rooms", response_model=List[RoomResponse])
def get_rooms(db: Session = Depends(get_db)):
    """
    Existing system compatibility C2: GET /rooms
    Must return list of rooms with id, name, capacity, location.
    """
    rooms = db.query(Room).all()
    return rooms

@router.get("/bookings", response_model=List[BookingResponse])
def get_bookings(room_id: int | None = None, db: Session = Depends(get_db)):
    stmt = select(Booking)
    if room_id is not None:
        stmt = stmt.where(Booking.room_id == room_id)
    bookings = db.scalars(stmt).all()
    
    res = []
    for b in bookings:
        res.append(BookingResponse(
            id=str(b.id),
            room_id=int(b.room_id),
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
    Checks room existence, empty user, invalid timezone, datetime format, and conflict rule R4 / R5.
    """
    if not req.user or not req.user.strip():
        raise HTTPException(status_code=400, detail="User field cannot be empty")

    room = db.query(Room).filter(Room.id == req.room_id).with_for_update().first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    if req.timezone and not validate_timezone(req.timezone):
        raise HTTPException(status_code=400, detail="Invalid timezone specified")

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
        room_id=int(booking.room_id),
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
    if not req.user or not req.user.strip():
        raise HTTPException(status_code=400, detail="User field cannot be empty")

    room = db.query(Room).filter(Room.id == req.room_id).with_for_update().first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    if req.timezone and not validate_timezone(req.timezone):
        raise HTTPException(status_code=400, detail="Invalid timezone specified")

    if req.weekly_repeat is None:
        raise HTTPException(status_code=400, detail="Invalid recurrence rule")

    try:
        start_dt = parse_iso_datetime(req.start_time)
        end_dt = parse_iso_datetime(req.end_time)
        repeat_until_date = date.fromisoformat(req.repeat_until)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid timestamp or repeat_until format")

    if end_dt <= start_dt:
        raise HTTPException(status_code=400, detail="End time must be after start time")

    if repeat_until_date < start_dt.date():
        raise HTTPException(status_code=400, detail="repeat_until date cannot be before start_time date")

    # Limit maximum recurrence series length to 1 year (366 days)
    if repeat_until_date > start_dt.date() + timedelta(days=366):
        raise HTTPException(status_code=400, detail="Recurrence range exceeds maximum allowed limit of 1 year")

    tz_name: str = str(req.timezone or room.timezone or "UTC")
    
    series_id = f"series-{uuid.uuid4()}"
    created_bookings = []
    skipped_count = 0

    try:
        # Step 1: Create RecurringSeries
        series_obj = RecurringSeries(
            id=series_id,
            room_id=req.room_id,
            user=req.user,
            recurrence_rule="WEEKLY" if req.weekly_repeat else "CUSTOM",
            start_date=start_dt,
            end_date=datetime.combine(repeat_until_date, datetime.max.time()),
        )
        db.add(series_obj)

        # Step 2: flush() parent record to PostgreSQL within the open transaction
        db.flush()

        # Step 3: Generate occurrences
        candidate_occurrences = generate_wall_clock_occurrences(
            start_dt, end_dt, repeat_until_date, tz_name
        )

        # Step 4 & 5: Check conflicts & Create non-conflicting bookings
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

        # Step 6: commit() single transaction
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create recurring series: {str(e)}")

    response_occurrences = []
    for b in created_bookings:
        db.refresh(b)
        response_occurrences.append(BookingResponse(
            id=str(b.id),
            room_id=int(b.room_id),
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
        room_id=int(booking.room_id),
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
        # Determine cutoff based on room's local wall-clock time
        first_booking = bookings[0]
        room = db.query(Room).filter(Room.id == first_booking.room_id).first()
        tz_name = first_booking.timezone or (room.timezone if room else "UTC")
        tz = get_zoneinfo(tz_name)
        now_instant = datetime.now(timezone.utc)
        cutoff = now_instant.astimezone(tz).replace(tzinfo=None)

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
            Room(id=3, name="Aurora", capacity=8, location="Floor 3 - West", timezone="America/Denver"),
            Room(id=4, name="Basalt", capacity=4, location="Floor 2 - East", timezone="Europe/Berlin"),
            Room(id=9, name="Cinder", capacity=12, location="Floor 1 - North", timezone="UTC"),
            Room(id=17, name="Dune", capacity=6, location="Floor 4 - South", timezone="UTC")
        ]
        db.add_all(seed_rooms)
        db.commit()
    db.close()
