# RoomLoop - Internal Meeting-Room Booking System

RoomLoop is a Python & FastAPI-based meeting room booking API system designed to manage room availability, single and recurring bookings, user management, timezone normalizations (including daylight saving time shifts), and conflict resolution powered by PostgreSQL & SQLAlchemy.

---

## 🏛️ System Architecture

```
FastAPI
   │
   ├── Booking Service
   │      ├── Single booking
   │      ├── Recurring booking generation
   │      ├── Conflict detection
   │      └── Cancellation
   │
   ├── SQLAlchemy
   │
   └── PostgreSQL
          ├── rooms
          ├── users
          ├── bookings
          └── recurring_series
```

---

## 🚀 Features & What Has Been Done

### 1. Database Architecture & PostgreSQL Integration (`app/models.py`, `app/database.py`)
- Configured PostgreSQL support using `psycopg2-binary` and SQLAlchemy.
- Defined 4 relational tables:
  - `rooms`: Room metadata (ID, name, capacity, location, timezone).
  - `users`: User identity & management (ID, email, name, creation timestamp).
  - `recurring_series`: Tracking recurring booking parents (ID, room_id, user, rule, start/end dates).
  - `bookings`: Single booking slots linked to rooms and optional recurring series.
- Seamless fallback to `sqlite:///:memory:` for rapid in-memory automated testing.

### 2. Conflict Detection Engine (`app/modules/conflicts/` & `service.py`)
- Implements strict interval overlap logic: `max(start1, start2) < min(end1, end2)`.
- Handles back-to-back bookings (`end1 == start2` or `start1 == end2`) seamlessly without reporting false conflicts.
- Normalizes timezone-aware vs. naive datetimes safely, resolving uninitialized variable bugs (`s_dt`, `e_dt`).
- Ignores cancelled bookings during conflict evaluation.

### 3. Service Endpoints (`app/main.py`)
- **Users Management (`GET /users`, `POST /users`)**: Create and list users.
- **Single Booking (`POST /bookings`)**: Creates individual bookings, validates inputs (400 for bad ISO format or `end_time <= start_time`), and rejects conflicting time slots (409 Conflict).
- **Recurring Booking (`POST /bookings/recurring`)**: Generates occurrences across daily or weekly intervals, inserting entries into both `recurring_series` and `bookings`. Respects DST adjustments.
- **Series Management (`DELETE /series/{series_id}`)**: Cancels all instances of a recurring booking series.

---

## 🛠️ How to Set Up & Run

### Prerequisites
- **Python 3.10+** installed.
- **PostgreSQL** running locally or via Docker (optional for server run, SQLite fallback used for pytest).

### 1. Environment Setup & Installation
Activate the virtual environment and install backend dependencies:

```bash
# Navigate to workspace root
cd /Users/jayasankarr/Roomloop

# Activate existing venv
source .venv/bin/activate

# Install backend dependencies (including psycopg2-binary)
pip install -r backend/requirements.txt
```

### 2. PostgreSQL Configuration (Environment Variables)
By default, the application connects to PostgreSQL using:
```bash
export DATABASE_URL="postgresql://postgres:postgres@localhost:5432/RoomLoop"
```

---

## 🖥️ Running the Backend Server

Start the FastAPI application using python or uvicorn:

```bash
# Option A: Using .venv python directly from workspace root
PYTHONPATH=backend .venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Option B: After activating venv (source .venv/bin/activate)
PYTHONPATH=backend python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Once running, the backend API will be available at `http://127.0.0.1:8000`.

---

## 🌐 Running & Interacting with the Frontend

### Interactive API Documentation (Built-in Frontend)
FastAPI automatically provides interactive UI documentation pages:
- **Swagger UI (Interactive API Tester)**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **ReDoc Documentation**: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

### Custom Web Frontend Integration
CORS middleware is configured (`allow_origins=["*"]`) in `app/main.py`. Any frontend client (React, Vue, Next.js, or plain HTML/JS) can make requests to `http://127.0.0.1:8000`.

---

## 🧪 How to Run Tests

The project includes 11 automated unit tests in `pytest` covering users, single bookings, recurring series, timezone/DST handling, conflict detection, cancellations, and transaction rollbacks.

Run tests using:

```bash
# Run all backend unit tests from workspace root
PYTHONPATH=backend pytest
```

or explicitly via the virtual environment python:

```bash
PYTHONPATH=backend .venv/bin/pytest
```

### Test Coverage Highlights
- `test_create_single_booking`: Verifies creation of valid single bookings.
- `test_booking_conflict`: Ensures 409 Conflict is returned when trying to double-book a slot.
- `test_create_and_get_users`: Verifies User CRUD endpoints and table operations.
- `test_recurring_series_db_entry`: Ensures `recurring_series` parent records are populated.
- `test_dst_transition_handling`: Verifies wall-clock time consistency across DST boundaries.
- `test_cancel_series`: Ensures cancellation of a full recurring series works as expected.
