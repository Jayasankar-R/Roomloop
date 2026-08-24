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

@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    
    # Seed rooms
    room_denver = Room(id="room-denver", name="Denver Conference Room", capacity=10, location="Denver HQ", timezone="America/Denver")
    room_berlin = Room(id="room-berlin", name="Berlin Innovation Hub", capacity=15, location="Berlin HQ", timezone="Europe/Berlin")
    room_utc = Room(id="room-utc", name="Global Sync Room", capacity=20, location="Virtual", timezone="UTC")
    
    db.add_all([room_denver, room_berlin, room_utc])
    db.commit()
    db.close()
    yield
    Base.metadata.drop_all(bind=engine)


client = TestClient(app)

# 1. Single booking creation
def test_create_single_booking():
    response = client.post("/bookings", json={
        "room_id": "room-denver",
        "user": "alice@roomloop.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["room_id"] == "room-denver"
    assert data["user"] == "alice@roomloop.com"
    assert data["status"] == "CONFIRMED"
    assert "id" in data

# 2. Recurring booking upfront creation
def test_create_recurring_booking_upfront():
    response = client.post("/bookings/recurring", json={
        "room_id": "room-berlin",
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
        "room_id": "room-denver",
        "user": "dave@roomloop.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00"
    })
    assert res1.status_code == 201

    # Booking 2 starts right when Booking 1 ends: 10:00 - 11:00
    res2 = client.post("/bookings", json={
        "room_id": "room-denver",
        "user": "eve@roomloop.com",
        "start_time": "2026-09-01T10:00:00",
        "end_time": "2026-09-01T11:00:00"
    })
    assert res2.status_code == 201

# 4. Explicit test: Recurring one conflict skipped
def test_recurring_one_conflict_skipped():
    # Pre-book Sept 8 slot
    client.post("/bookings", json={
        "room_id": "room-berlin",
        "user": "charlie@roomloop.com",
        "start_time": "2026-09-08T10:00:00",
        "end_time": "2026-09-08T11:00:00"
    })

    # Now create recurring booking that lands on Sept 1, 8, 15, 22
    response = client.post("/bookings/recurring", json={
        "room_id": "room-berlin",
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
        "room_id": "room-berlin",
        "user": "charlie@roomloop.com",
        "start_time": "2026-09-08T10:00:00",
        "end_time": "2026-09-08T11:00:00"
    })
    client.post("/bookings", json={
        "room_id": "room-berlin",
        "user": "diana@roomloop.com",
        "start_time": "2026-09-15T10:00:00",
        "end_time": "2026-09-15T11:00:00"
    })

    # Create recurring booking for Sept 1, 8, 15, 22
    response = client.post("/bookings/recurring", json={
        "room_id": "room-berlin",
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
        "room_id": "invalid-room-id",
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
        "room_id": "room-utc",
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

    all_bookings = client.get(f"/bookings?room_id=room-utc").json()
    past_bookings = [b for b in all_bookings if b["start_time"] < "2026-09-10"]
    assert all(b["status"] == "CONFIRMED" for b in past_bookings)

# 8. Explicit test: Cancel series cancels future instances
def test_cancel_series_cancels_future():
    res = client.post("/bookings/recurring", json={
        "room_id": "room-utc",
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

    all_bookings = client.get(f"/bookings?room_id=room-utc").json()
    future_bookings = [b for b in all_bookings if b["start_time"] >= "2026-09-10"]
    assert all(b["status"] == "CANCELLED" for b in future_bookings)

# 9. Explicit test: Denver DST wall clock time
def test_denver_dst_wall_clock_time():
    res_denver = client.post("/bookings/recurring", json={
        "room_id": "room-denver",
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
    assert "name" in first_room
    assert "capacity" in first_room
    assert "location" in first_room

# 11. ISO timestamp format compatibility
def test_timestamp_format_compatibility():
    res1 = client.post("/bookings", json={
        "room_id": "room-utc",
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
        "room_id": "room-denver",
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
    assert series_entry.room_id == "room-denver"
    assert series_entry.user == "diana@roomloop.com"
    assert series_entry.recurrence_rule == "WEEKLY"
    db.close()

# 14. API Validation Tests
def test_validation_end_time_before_start_time():
    res = client.post("/bookings", json={
        "room_id": "room-denver",
        "user": "test@example.com",
        "start_time": "2026-09-01T10:00:00",
        "end_time": "2026-09-01T09:00:00"
    })
    assert res.status_code == 400

def test_validation_invalid_datetime():
    res = client.post("/bookings", json={
        "room_id": "room-denver",
        "user": "test@example.com",
        "start_time": "not-a-datetime",
        "end_time": "2026-09-01T10:00:00"
    })
    assert res.status_code == 400

def test_validation_invalid_timezone():
    res = client.post("/bookings", json={
        "room_id": "room-denver",
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "timezone": "Invalid/Timezone_Name"
    })
    assert res.status_code == 400

def test_validation_empty_user():
    res = client.post("/bookings", json={
        "room_id": "room-denver",
        "user": "  ",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00"
    })
    assert res.status_code == 400

def test_validation_invalid_room():
    res = client.post("/bookings", json={
        "room_id": "non-existent-room",
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00"
    })
    assert res.status_code == 404

def test_validation_repeat_until_before_start():
    res = client.post("/bookings/recurring", json={
        "room_id": "room-denver",
        "user": "test@example.com",
        "start_time": "2026-09-10T09:00:00",
        "end_time": "2026-09-10T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-01"
    })
    assert res.status_code == 400

def test_validation_extremely_long_recurrence():
    res = client.post("/bookings/recurring", json={
        "room_id": "room-denver",
        "user": "test@example.com",
        "start_time": "2026-09-01T09:00:00",
        "end_time": "2026-09-01T10:00:00",
        "weekly_repeat": True,
        "repeat_until": "2029-09-01"
    })
    assert res.status_code == 400
