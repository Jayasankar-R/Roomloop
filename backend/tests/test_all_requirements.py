import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import os
from datetime import datetime, date, timedelta

from app.main import app
from app.database import Base, get_db
from app.models import Room, Booking, BookingStatus, RecurringSeries

SQLALCHEMY_TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    os.getenv("DATABASE_URL", "postgresql://jayasankarr@localhost:5432/RoomLoop")
)

engine = create_engine(SQLALCHEMY_TEST_DATABASE_URL)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

ROOM_DENVER_ID = 3
ROOM_BERLIN_ID = 4
ROOM_UTC_ID = 9

@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    
    # Seed rooms with integer IDs
    room_denver = Room(id=ROOM_DENVER_ID, name="Denver Conference Room", capacity=10, location="Denver HQ", timezone="America/Denver")
    room_berlin = Room(id=ROOM_BERLIN_ID, name="Berlin Innovation Hub", capacity=15, location="Berlin HQ", timezone="Europe/Berlin")
    room_utc = Room(id=ROOM_UTC_ID, name="Global Sync Room", capacity=20, location="Virtual", timezone="UTC")
    
    db.add_all([room_denver, room_berlin, room_utc])
    db.commit()
    db.close()
    yield
    Base.metadata.drop_all(bind=engine)


client = TestClient(app)

# 1. Single booking creation
def test_create_single_booking():
    response = client.post("/bookings", json={
        "room_id": ROOM_DENVER_ID,
        "user": "alice@roomloop.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["room_id"] == ROOM_DENVER_ID
    assert data["user"] == "alice@roomloop.com"
    assert data["status"] == "CONFIRMED"
    assert "id" in data

# 2. Recurring booking upfront creation
def test_create_recurring_booking_upfront():
    response = client.post("/bookings/recurring", json={
        "room_id": ROOM_BERLIN_ID,
        "user": "bob@roomloop.com",
        "start_time": "2026-09-01T10:00:00",
        "end_time": "2026-09-01T11:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-22"
    })
    assert response.status_code == 201
    data = response.json()
    assert "series_id" in data
    assert data["created_count"] == 4 # Sept 1, Sept 8, Sept 15, Sept 22
    assert data["skipped_count"] == 0
    assert len(data["occurrences"]) == 4

# 3. Explicit test: Back-to-back bookings allowed
def test_back_to_back_booking_allowed():
    # Booking 1: 09:00 - 10:00
    res1 = client.post("/bookings", json={
        "room_id": ROOM_DENVER_ID,
        "user": "dave@roomloop.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00"
    })
    assert res1.status_code == 201

    # Booking 2 starts right when Booking 1 ends: 10:00 - 11:00
    res2 = client.post("/bookings", json={
        "room_id": ROOM_DENVER_ID,
        "user": "eve@roomloop.com",
        "start_time": "2026-09-01T10:00:00",
        "end_time": "2026-09-01T11:00:00"
    })
    assert res2.status_code == 201

# 4. Explicit test: Recurring one conflict skipped
def test_recurring_one_conflict_skipped():
    # Pre-book Sept 8 slot
    client.post("/bookings", json={
        "room_id": ROOM_BERLIN_ID,
        "user": "charlie@roomloop.com",
        "start_time": "2026-09-08T10:00:00",
        "end_time": "2026-09-08T11:00:00"
    })

    # Now create recurring booking that lands on Sept 1, 8, 15, 22
    response = client.post("/bookings/recurring", json={
        "room_id": ROOM_BERLIN_ID,
        "user": "bob@roomloop.com",
        "start_time": "2026-09-01T10:00:00",
        "end_time": "2026-09-01T11:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-22"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["created_count"] == 3 # Sept 1, 15, 22
    assert data["skipped_count"] == 1 # Sept 8 skipped

# 5. Explicit test: Recurring two conflicts skipped
def test_recurring_two_conflicts_skipped():
    # Pre-book Sept 8 and Sept 15 slots
    client.post("/bookings", json={
        "room_id": ROOM_BERLIN_ID,
        "user": "charlie@roomloop.com",
        "start_time": "2026-09-08T10:00:00",
        "end_time": "2026-09-08T11:00:00"
    })
    client.post("/bookings", json={
        "room_id": ROOM_BERLIN_ID,
        "user": "diana@roomloop.com",
        "start_time": "2026-09-15T10:00:00",
        "end_time": "2026-09-15T11:00:00"
    })

    # Create recurring booking for Sept 1, 8, 15, 22
    response = client.post("/bookings/recurring", json={
        "room_id": ROOM_BERLIN_ID,
        "user": "bob@roomloop.com",
        "start_time": "2026-09-01T10:00:00",
        "end_time": "2026-09-01T11:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-22"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["created_count"] == 2 # Sept 1, 22
    assert data["skipped_count"] == 2 # Sept 8, 15 skipped

# 6. Explicit test: Recurring transaction rollback
def test_recurring_transaction_rollback():
    db = TestingSessionLocal()
    initial_series_count = db.query(RecurringSeries).count()
    initial_booking_count = db.query(Booking).count()
    db.close()

    # Attempt to post recurring booking for non-existent room (triggers 404 & rollback)
    res = client.post("/bookings/recurring", json={
        "room_id": 99999,
        "user": "test@roomloop.com",
        "start_time": "2026-09-01T10:00:00",
        "end_time": "2026-09-01T11:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-22"
    })
    assert res.status_code == 404

    db = TestingSessionLocal()
    assert db.query(RecurringSeries).count() == initial_series_count
    assert db.query(Booking).count() == initial_booking_count
    db.close()

# 7. Explicit test: Cancel series preserves past instances
def test_cancel_series_preserves_past():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_UTC_ID,
        "user": "frank@roomloop.com",
        "start_time": "2026-09-01T14:00:00",
        "end_time": "2026-09-01T15:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-22"
    })
    series_id = res.json()["series_id"]

    cancel_res = client.delete(f"/series/{series_id}?now_str=2026-09-10T00:00:00")
    assert cancel_res.status_code == 200
    assert cancel_res.json()["preserved_count"] == 2 # Sept 1 & Sept 8

    all_bookings = client.get(f"/bookings?room_id={ROOM_UTC_ID}").json()
    past_bookings = [b for b in all_bookings if b["start_time"] < "2026-09-10"]
    assert all(b["status"] == "CONFIRMED" for b in past_bookings)

# 8. Explicit test: Cancel series cancels future instances
def test_cancel_series_cancels_future():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_UTC_ID,
        "user": "frank@roomloop.com",
        "start_time": "2026-09-01T14:00:00",
        "end_time": "2026-09-01T15:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-22"
    })
    series_id = res.json()["series_id"]

    cancel_res = client.delete(f"/series/{series_id}?now_str=2026-09-10T00:00:00")
    assert cancel_res.status_code == 200
    assert cancel_res.json()["cancelled_count"] == 2 # Sept 15 & Sept 22

    all_bookings = client.get(f"/bookings?room_id={ROOM_UTC_ID}").json()
    future_bookings = [b for b in all_bookings if b["start_time"] >= "2026-09-10"]
    assert all(b["status"] == "CANCELLED" for b in future_bookings)

# 9. Explicit test: Denver DST wall clock time
def test_denver_dst_wall_clock_time():
    res_denver = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "grace@roomloop.com",
        "start_time": "2026-10-25T09:00:00",
        "end_time": "2026-10-25T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-11-08",
        "timezone": "America/Denver"
    })
    assert res_denver.status_code == 201
    occs = res_denver.json()["occurrences"]
    assert len(occs) == 3
    for occ in occs:
        assert "09:00:00" in occ["start_time"]

# 10. Explicit test: Get rooms response shape
def test_get_rooms_response_shape():
    res = client.get("/rooms")
    assert res.status_code == 200
    rooms = res.json()
    assert len(rooms) >= 3
    first_room = rooms[0]
    assert "id" in first_room
    assert isinstance(first_room["id"], int)
    assert "name" in first_room
    assert "capacity" in first_room

# 11. ISO timestamp format compatibility
def test_timestamp_format_compatibility():
    res1 = client.post("/bookings", json={
        "room_id": ROOM_UTC_ID,
        "user": "ian@roomloop.com",
        "start_time": "2026-12-01T10:00:00Z",
        "end_time": "2026-12-01T11:00:00Z"
    })
    assert res1.status_code == 201
    assert "2026-12-01T10:00:00" in res1.json()["start_time"]

# 12. Users CRUD API compatibility
def test_create_and_get_users():
    res_create = client.post("/users", json={
        "email": "charlie@roomloop.com",
        "name": "Charlie Brown"
    })
    assert res_create.status_code == 201
    data = res_create.json()
    assert data["email"] == "charlie@roomloop.com"
    assert data["name"] == "Charlie Brown"
    assert "id" in data

    res_list = client.get("/users")
    assert res_list.status_code == 200
    users = res_list.json()
    assert any(u["email"] == "charlie@roomloop.com" for u in users)

# 13. RecurringSeries database record creation
def test_recurring_series_db_entry():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "diana@roomloop.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-15",
        "timezone": "America/Denver"
    })
    assert res.status_code == 201
    series_id = res.json()["series_id"]

    db = TestingSessionLocal()
    series_entry = db.query(RecurringSeries).filter(RecurringSeries.id == series_id).first()
    assert series_entry is not None
    assert series_entry.room_id == ROOM_DENVER_ID
    assert series_entry.user == "diana@roomloop.com"
    assert series_entry.recurrence_rule == "WEEKLY"
    db.close()

# 14. API Validation Tests
def test_validation_end_time_before_start_time():
    res = client.post("/bookings", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-01T10:00:00",
        "end_time": "2026-09-01T09:00:00"
    })
    assert res.status_code == 400

def test_validation_invalid_datetime():
    res = client.post("/bookings", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "not-a-datetime",
        "end_time": "2026-09-01T10:00:00"
    })
    assert res.status_code == 400

def test_validation_invalid_timezone():
    res = client.post("/bookings", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "timezone": "Invalid/Timezone_Name"
    })
    assert res.status_code == 400

def test_validation_empty_user():
    res = client.post("/bookings", json={
        "room_id": ROOM_DENVER_ID,
        "user": "  ",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00"
    })
    assert res.status_code == 400

def test_validation_invalid_room():
    res = client.post("/bookings", json={
        "room_id": 99999,
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00"
    })
    assert res.status_code == 404

def test_validation_repeat_until_before_start():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-10T09:00:00",
        "end_time": "2026-09-10T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-01"
    })
    assert res.status_code == 400

def test_validation_extremely_long_recurrence():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2029-09-01"
    })
    assert res.status_code == 400

# 15. Schema Validation & Extra Fields (extra="forbid") Tests
def test_recurring_booking_weekly_repeat_true_accepted():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-15"
    })
    assert res.status_code == 201
    data = res.json()
    assert data["created_count"] == 3

def test_recurring_booking_weekly_repeat_false_accepted():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "weekly_repeat": False,
        "repeat_until": "2026-09-15"
    })
    assert res.status_code == 201
    data = res.json()
    assert "series_id" in data
    assert data["created_count"] == 3

def test_recurring_booking_repeat_rule_returns_422():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "repeat_rule": "weekly",
        "repeat_until": "2026-09-15"
    })
    assert res.status_code == 422

def test_recurring_booking_unknown_extra_field_returns_422():
    res = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-15",
        "random_extra_param": "foo"
    })
    assert res.status_code == 422

def test_single_booking_unknown_extra_field_returns_422():
    res = client.post("/bookings", json={
        "room_id": ROOM_DENVER_ID,
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "invalid_field": True
    })
    assert res.status_code == 422

# 16. Recurring Series Cancellation Timezone Cutoff Tests
def test_cancel_recurring_series_room_timezone_cutoff(monkeypatch):
    # Room timezone is America/Denver (UTC-6 in September MDT).
    # Create recurring series for Sept 15, Sept 22, Sept 29 at 09:00 Denver time.
    rec_res = client.post("/bookings/recurring", json={
        "room_id": ROOM_DENVER_ID,
        "user": "cancel_tz@example.com",
        "start_time": "2026-09-15T09:00:00",
        "end_time": "2026-09-15T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-29",
        "timezone": "America/Denver"
    })
    assert rec_res.status_code == 201
    series_id = rec_res.json()["series_id"]

    # Freeze current instant to 2026-09-15 14:30 UTC.
    # In America/Denver (MDT = UTC-6), 14:30 UTC is 08:30:00 MDT.
    # At 08:30 MDT, the 09:00 MDT booking on Sept 15 is in the FUTURE in Denver wall-clock time!
    # (If using local server naive datetime or un-converted UTC naive datetime like 14:30 naive,
    # 14:30 > 09:00 would incorrectly treat Sept 15 09:00 as past!)
    from datetime import timezone as dt_timezone
    fixed_instant = datetime(2026, 9, 15, 14, 30, 0, tzinfo=dt_timezone.utc)

    class MockDatetime:
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return fixed_instant.replace(tzinfo=None)
            return fixed_instant.astimezone(tz)

        @classmethod
        def combine(cls, *args, **kwargs):
            return datetime.combine(*args, **kwargs)

    import app.main
    monkeypatch.setattr(app.main, "datetime", MockDatetime)

    # Cancel series without supplying now_str
    cancel_res = client.delete(f"/series/{series_id}")
    assert cancel_res.status_code == 200
    data = cancel_res.json()
    # All 3 occurrences (Sept 15, 22, 29) should be cancelled because in Denver time (08:30 MDT) Sept 15 09:00 is in the future.
    assert data["cancelled_count"] == 3
    assert data["preserved_count"] == 0

def test_cancel_recurring_series_explicit_now_str():
    rec_res = client.post("/bookings/recurring", json={
        "room_id": ROOM_BERLIN_ID,
        "user": "explicit_now@example.com",
        "start_time": "2026-09-15T09:00:00",
        "end_time": "2026-09-15T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-29",
        "timezone": "Europe/Berlin"
    })
    assert rec_res.status_code == 201
    series_id = rec_res.json()["series_id"]

    # Supply explicit now_str = "2026-09-20T00:00:00"
    # Sept 15 instance is past (preserved), Sept 22 and Sept 29 are future (cancelled).
    cancel_res = client.delete(f"/series/{series_id}?now_str=2026-09-20T00:00:00")
    assert cancel_res.status_code == 200
    data = cancel_res.json()
    assert data["cancelled_count"] == 2
    assert data["preserved_count"] == 1

# 17. Concurrency Test for Race Guard
import concurrent.futures

def test_concurrent_booking_attempts_prevent_double_booking():
    """
    Launches two concurrent booking requests for the exact same room and overlapping time slot.
    Verifies that pessimistic row locking on the Room row serializes the requests so that:
    1. Exactly one request succeeds with HTTP 201.
    2. The other request fails with HTTP 409 Conflict.
    3. Exactly one booking row exists in the database for that interval.
    """
    payload_user1 = {
        "room_id": ROOM_DENVER_ID,
        "user": "user1_concurrent@example.com",
        "start_time": "2026-12-01T14:00:00",
        "end_time": "2026-12-01T15:00:00"
    }

    payload_user2 = {
        "room_id": ROOM_DENVER_ID,
        "user": "user2_concurrent@example.com",
        "start_time": "2026-12-01T14:30:00",
        "end_time": "2026-12-01T15:30:00"
    }

    def make_request(payload):
        # Create a dedicated TestClient instance per thread so each uses its own DB session
        local_client = TestClient(app)
        return local_client.post("/bookings", json=payload)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(make_request, payload_user1)
        f2 = executor.submit(make_request, payload_user2)
        r1 = f1.result()
        r2 = f2.result()

    status_codes = [r1.status_code, r2.status_code]
    assert 201 in status_codes
    assert 409 in status_codes

    # Verify only 1 booking exists in DB for this timeframe
    db = TestingSessionLocal()
    b_count = db.query(Booking).filter(
        Booking.room_id == ROOM_DENVER_ID,
        Booking.start_time < datetime(2026, 12, 1, 15, 30),
        Booking.end_time > datetime(2026, 12, 1, 14, 0),
        Booking.status == BookingStatus.CONFIRMED.value
    ).count()
    db.close()
    assert b_count == 1



