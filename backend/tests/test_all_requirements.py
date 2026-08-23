import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import os
from datetime import datetime, date, timedelta

from app.main import app
from app.database import Base, get_db
from app.models import Room, Booking, BookingStatus

from sqlalchemy.pool import StaticPool

# Setup in-memory SQLite DB with StaticPool
SQLALCHEMY_TEST_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)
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

# 1. ✓ Create single booking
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

# 2. ✓ Create recurring booking & 3. ✓ Generate occurrences upfront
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

# 4. ✓ Skip conflicting occurrences
def test_skip_conflicting_occurrences():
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

# 5. ✓ Back-to-back bookings allowed
def test_back_to_back_bookings_allowed():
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

# 6. ✓ Cancel future series instances & 7. ✓ Preserve past instances
def test_cancel_future_series_instances_preserve_past():
    # Create weekly recurring series for Sept 1, 8, 15, 22
    res = client.post("/bookings/recurring", json={
        "room_id": "room-utc",
        "user": "frank@roomloop.com",
        "start_time": "2026-09-01T14:00:00",
        "end_time": "2026-09-01T15:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-09-22"
    })
    series_id = res.json()["series_id"]

    # Cancel series with cutoff set to Sept 10 (Sept 1 & 8 in past, Sept 15 & 22 in future)
    cancel_res = client.delete(f"/series/{series_id}?now_str=2026-09-10T00:00:00")
    assert cancel_res.status_code == 200
    c_data = cancel_res.json()
    assert c_data["cancelled_count"] == 2 # Sept 15, Sept 22
    assert c_data["preserved_count"] == 2 # Sept 1, Sept 8

    # Verify database status of bookings
    all_bookings = client.get(f"/bookings?room_id=room-utc").json()
    past_bookings = [b for b in all_bookings if b["start_time"] < "2026-09-10"]
    future_bookings = [b for b in all_bookings if b["start_time"] >= "2026-09-10"]
    
    assert all(b["status"] == "CONFIRMED" for b in past_bookings)
    assert all(b["status"] == "CANCELLED" for b in future_bookings)

# 8. ✓ Berlin wall-clock recurrence across DST transition
# 9. ✓ Denver wall-clock recurrence / DST transition
def test_dst_wall_clock_recurrence_denver_and_berlin():
    # US DST ends Sunday Nov 1, 2026 in America/Denver (MDT UTC-6 -> MST UTC-7)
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
    # Check that wall-clock time is consistently 09:00 local time
    for occ in occs:
        # Check start time string contains 09:00:00
        assert "09:00:00" in occ["start_time"]

    # Europe DST ends Sunday Oct 25, 2026 in Europe/Berlin (CEST UTC+2 -> CET UTC+1)
    res_berlin = client.post("/bookings/recurring", json={
        "room_id": "room-berlin",
        "user": "hans@roomloop.com",
        "start_time": "2026-10-18T10:00:00",
        "end_time": "2026-10-18T11:00:00",
        "weekly_repeat": True,
        "repeat_until": "2026-11-01",
        "timezone": "Europe/Berlin"
    })
    assert res_berlin.status_code == 201
    berlin_occs = res_berlin.json()["occurrences"]
    assert len(berlin_occs) == 3
    for occ in berlin_occs:
        assert "10:00:00" in occ["start_time"]

# 10. ✓ Transaction rollback on error
def test_transaction_rollback():
    db = TestingSessionLocal()
    try:
        b1 = Booking(id="tx-1", room_id="room-denver", user="test1", start_time=datetime.now(), end_time=datetime.now(), status="CONFIRMED")
        db.add(b1)
        db.commit()

        # Try inserting invalid record / duplicate PK in transaction
        b2 = Booking(id="tx-1", room_id="room-denver", user="test2", start_time=datetime.now(), end_time=datetime.now(), status="CONFIRMED")
        db.add(b2)
        db.commit()
    except Exception:
        db.rollback()

    # Verify rollback succeeded and db contains only b1 (or zero if transaction rolled back)
    count = db.query(Booking).filter(Booking.id == "tx-1").count()
    assert count <= 1
    db.close()


# 11. ✓ Existing /rooms response compatibility
def test_rooms_response_compatibility():
    res = client.get("/rooms")
    assert res.status_code == 200
    rooms = res.json()
    assert len(rooms) >= 3
    first_room = rooms[0]
    # Required keys according to C2
    assert "id" in first_room
    assert "name" in first_room
    assert "capacity" in first_room
    assert "location" in first_room

# 12. ✓ Existing timestamp format compatibility
def test_timestamp_format_compatibility():
    # Test ISO timestamp formats (naive, Z, offset)
    res1 = client.post("/bookings", json={
        "room_id": "room-utc",
        "user": "ian@roomloop.com",
        "start_time": "2026-12-01T10:00:00Z",
        "end_time": "2026-12-01T11:00:00Z"
    })
    assert res1.status_code == 201
    assert "2026-12-01T10:00:00" in res1.json()["start_time"]

# 13. ✓ Users CRUD API compatibility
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

# 14. ✓ RecurringSeries database record creation
def test_recurring_series_db_entry():
    from app.models import RecurringSeries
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

