import uuid
from datetime import datetime, timedelta, timezone
from app.database import engine, SessionLocal, Base
from app.models import User, Room, Booking, BookingStatus, RecurringSeries

def seed_db():
    print("Creating PostgreSQL tables if they don't exist...")
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        # Seed Users
        existing_users = {u.email for u in db.query(User).all()}
        dummy_users = [
            User(id="usr_alice", email="alice@example.com", name="Alice Smith"),
            User(id="usr_bob", email="bob@example.com", name="Bob Jones"),
            User(id="usr_charlie", email="charlie@example.com", name="Charlie Brown"),
            User(id="usr_diana", email="diana@example.com", name="Diana Prince"),
            User(id="usr_evan", email="evan@example.com", name="Evan Wright"),
        ]
        users_added = 0
        for user in dummy_users:
            if user.email not in existing_users:
                db.add(user)
                users_added += 1

        # Seed Rooms
        existing_rooms = {r.id for r in db.query(Room).all()}
        dummy_rooms = [
            Room(id="room_101", name="Apollo Conference Room", capacity=10, location="Floor 1", timezone="America/New_York"),
            Room(id="room_102", name="Boardroom East", capacity=20, location="Floor 2", timezone="America/New_York"),
            Room(id="room_103", name="Innovation Lab", capacity=6, location="Floor 3", timezone="Europe/London"),
            Room(id="room_104", name="Focus Room 1", capacity=4, location="Floor 1", timezone="UTC"),
            Room(id="room_105", name="Executive Suite", capacity=15, location="Floor 4", timezone="America/Los_Angeles"),
        ]
        rooms_added = 0
        for room in dummy_rooms:
            if room.id not in existing_rooms:
                db.add(room)
                rooms_added += 1

        db.commit()

        # Seed Recurring Series
        existing_series = {s.id for s in db.query(RecurringSeries).all()}
        series_id_1 = "series_weekly_standup"
        if series_id_1 not in existing_series:
            now_dt = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            series_obj = RecurringSeries(
                id=series_id_1,
                room_id="room_101",
                user="alice@example.com",
                recurrence_rule="WEEKLY",
                start_date=now_dt,
                end_date=now_dt + timedelta(days=28)
            )
            db.add(series_obj)
            db.commit()

        # Seed Bookings
        existing_booking_count = db.query(Booking).count()
        if existing_booking_count == 0:
            now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            
            bookings = [
                # Single confirmed booking today
                Booking(
                    id=f"book_{uuid.uuid4().hex[:8]}",
                    room_id="room_101",
                    user="alice@example.com",
                    start_time=now + timedelta(hours=2),
                    end_time=now + timedelta(hours=3),
                    status=BookingStatus.CONFIRMED.value,
                    timezone="America/New_York"
                ),
                # Single confirmed booking tomorrow
                Booking(
                    id=f"book_{uuid.uuid4().hex[:8]}",
                    room_id="room_102",
                    user="bob@example.com",
                    start_time=now + timedelta(days=1, hours=4),
                    end_time=now + timedelta(days=1, hours=5),
                    status=BookingStatus.CONFIRMED.value,
                    timezone="America/New_York"
                ),
                # Single booking in Innovation Lab (London timezone)
                Booking(
                    id=f"book_{uuid.uuid4().hex[:8]}",
                    room_id="room_103",
                    user="charlie@example.com",
                    start_time=now + timedelta(days=2, hours=1),
                    end_time=now + timedelta(days=2, hours=2),
                    status=BookingStatus.CONFIRMED.value,
                    timezone="Europe/London"
                ),
                # Part of weekly series
                Booking(
                    id=f"book_{uuid.uuid4().hex[:8]}",
                    room_id="room_101",
                    user="alice@example.com",
                    start_time=now + timedelta(days=7),
                    end_time=now + timedelta(days=7, hours=1),
                    status=BookingStatus.CONFIRMED.value,
                    series_id=series_id_1,
                    timezone="America/New_York"
                ),
                # Cancelled booking example
                Booking(
                    id=f"book_{uuid.uuid4().hex[:8]}",
                    room_id="room_104",
                    user="diana@example.com",
                    start_time=now + timedelta(hours=5),
                    end_time=now + timedelta(hours=6),
                    status=BookingStatus.CANCELLED.value,
                    timezone="UTC"
                )
            ]
            db.add_all(bookings)
            db.commit()
            print(f"Added {len(bookings)} dummy bookings.")

        print(f"Database seeded successfully! (Users added: {users_added}, Rooms added: {rooms_added})")

    except Exception as e:
        db.rollback()
        print(f"Error seeding database: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    seed_db()
