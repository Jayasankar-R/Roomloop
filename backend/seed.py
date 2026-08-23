import uuid
from datetime import datetime, timedelta, timezone
from app.database import engine, SessionLocal, Base
from app.models import User, Room, Booking, BookingStatus, RecurringSeries

def seed_db():
    print("Creating tables if they don't exist...")
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        # Check if users exist
        if db.query(User).count() == 0:
            print("Seeding Users...")
            users = [
                User(id="usr_1", email="alice@example.com", name="Alice Smith"),
                User(id="usr_2", email="bob@example.com", name="Bob Jones"),
                User(id="usr_3", email="charlie@example.com", name="Charlie Brown"),
            ]
            db.add_all(users)
            db.commit()

        # Check if rooms exist
        if db.query(Room).count() == 0:
            print("Seeding Rooms...")
            rooms = [
                Room(id="room_101", name="Apollo Conference Room", capacity=10, location="Floor 1", timezone="America/New_York"),
                Room(id="room_102", name="Boardroom East", capacity=20, location="Floor 2", timezone="America/New_York"),
                Room(id="room_103", name="Innovation Lab", capacity=6, location="Floor 3", timezone="Europe/London"),
                Room(id="room_104", name="Focus Room 1", capacity=4, location="Floor 1", timezone="UTC"),
            ]
            db.add_all(rooms)
            db.commit()

        # Check if sample bookings exist
        if db.query(Booking).count() == 0:
            print("Seeding Bookings...")
            now = datetime.now(timezone.utc)
            start1 = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            end1 = start1 + timedelta(hours=1)

            start2 = now.replace(minute=0, second=0, microsecond=0) + timedelta(days=1, hours=2)
            end2 = start2 + timedelta(hours=1)

            bookings = [
                Booking(
                    id=f"book_{uuid.uuid4().hex[:8]}",
                    room_id="room_101",
                    user="alice@example.com",
                    start_time=start1,
                    end_time=end1,
                    status=BookingStatus.CONFIRMED.value,
                    timezone="America/New_York"
                ),
                Booking(
                    id=f"book_{uuid.uuid4().hex[:8]}",
                    room_id="room_102",
                    user="bob@example.com",
                    start_time=start2,
                    end_time=end2,
                    status=BookingStatus.CONFIRMED.value,
                    timezone="America/New_York"
                )
            ]
            db.add_all(bookings)
            db.commit()

        print("Database seeded successfully!")

    except Exception as e:
        db.rollback()
        print(f"Error seeding database: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    seed_db()
