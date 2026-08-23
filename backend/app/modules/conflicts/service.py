from sqlalchemy.orm import Session
from app.models import Booking, BookingStatus
from datetime import datetime

def check_booking_conflict(
    db: Session,
    room_id: str,
    start_dt: datetime,
    end_dt: datetime,
    exclude_booking_id: str | None = None
) -> bool:
    """
    Checks if there is an overlapping CONFIRMED booking for the given room.
    Conflict rule (R4): Two intervals [start1, end1) and [start2, end2) overlap if:
        max(start1, start2) < min(end1, end2)
    Back-to-back bookings (end1 == start2 or start1 == end2) DO NOT conflict.
    Cancelled bookings DO NOT conflict.
    """
    # Fetch all confirmed bookings for this room
    query = db.query(Booking).filter(
        Booking.room_id == room_id,
        Booking.status == BookingStatus.CONFIRMED.value
    )
    if exclude_booking_id:
        query = query.filter(Booking.id != exclude_booking_id)

    existing_bookings = query.all()

    # Standardize comparison by normalizing timezone / naive status if needed
    for b in existing_bookings:
        b_start = b.start_time
        b_end = b.end_time

        s_dt = start_dt
        e_dt = end_dt

        # Ensure tz-awareness compatibility
        if b_start.tzinfo is not None and s_dt.tzinfo is None:
            b_start = b_start.replace(tzinfo=None)
            b_end = b_end.replace(tzinfo=None)
        elif b_start.tzinfo is None and s_dt.tzinfo is not None:
            s_dt = s_dt.replace(tzinfo=None)
            e_dt = e_dt.replace(tzinfo=None)

        # Check overlap: max(start1, start2) < min(end1, end2)
        overlap_start = max(b_start, s_dt)
        overlap_end = min(b_end, e_dt)

        if overlap_start < overlap_end:
            return True # Conflict found

    return False
