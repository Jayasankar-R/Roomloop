# RoomLoop - Internal Meeting-Room Booking System

RoomLoop is a Python & FastAPI-based meeting room booking API service designed to manage room availability, single and recurring bookings, conflict detection, series cancellations, and timezone-aware recurring schedules powered by PostgreSQL & SQLAlchemy.

---

## 🏛️ System Architecture

```text
FastAPI
   │
   ├── Users Management
   │      ├── List users (GET /users)
   │      └── Create user (POST /users)
   │
   ├── Rooms Management
   │      ├── List rooms (GET /rooms)
   │      └── Create room (POST /rooms)
   │
   ├── Booking Service
   │      ├── Single bookings (POST /bookings)
   │      ├── Recurring bookings (POST /bookings/recurring)
   │      ├── Conflict detection engine
   │      └── Series cancellation (DELETE /series/{series_id})
   │
   ├── Timezone & DST Engine (`zoneinfo`)
   │      └── Wall-clock time preservation
   │
   └── PostgreSQL
          ├── users
          ├── rooms
          ├── bookings
          └── recurring_series
```

---

## 🚀 Key Features

### 1. Database & Relational Schema (`app/models.py`, `app/database.py`)
- Configured with SQLAlchemy & PostgreSQL.
- Relational tables:
  - `rooms`: Metadata (ID, name, capacity).
  - `users`: User entity (ID, email, name, creation timestamp).
  - `recurring_series`: Parent record tracking recurring rules (`daily`, `weekly`), date boundaries, and room/user context.
  - `bookings`: Individual booking records linked to rooms and optionally to a `recurring_series`.

### 2. Conflict Detection Engine (`app/modules/conflicts/service.py`)
- **Strict Overlap Interval Logic**: `max(start1, start2) < min(end1, end2)`.
- **Back-to-Back Support**: Bookings ending exactly when the next begins (`end1 == start2`) are allowed without reporting false conflicts.
- **Cancelled Slots Excluded**: Bookings marked as `CANCELLED` are ignored during conflict checks, allowing slots to be re-booked immediately.
- **Same Room Scoping**: Bookings for the same time slot across different rooms execute without conflict.

### 3. Timezone & DST Support (`app/utils/timezone.py`)
- Preserves wall-clock time (e.g. 09:00 → 10:00) across Daylight Saving Time (DST) transitions (e.g., `America/Denver` and `Europe/Berlin`).
- Output timestamps conform to naive local ISO format (`YYYY-MM-DDTHH:MM:SS`).

### 4. Transactional Recurring Series Generation
- Recurring series creation runs inside a single database transaction.
- Partial failures trigger a complete rollback, leaving no orphaned series or booking records.
- Individual occurrence conflicts are skipped (`skipped_count`) without blocking valid occurrences from being scheduled (`created_count`).

---

## 🛠️ How to Set Up & Run

### Prerequisites
- **Python 3.10+**
- **PostgreSQL** running locally or via Docker
- **pip** and virtual environment tools

### 1. Environment Setup
From the project root:

```bash
# Navigate to workspace root
cd /Users/jayasankarr/Roomloop

# Activate virtual environment
source backend/venv/bin/activate

# Install backend dependencies
pip install -r backend/requirements.txt
```

### 2. PostgreSQL Configuration
Ensure the `RoomLoop` database exists in PostgreSQL, then configure the connection URL:

```bash
export DATABASE_URL="postgresql://jayasankarr@localhost:5432/RoomLoop"
```

---

## 🖥️ Running the Backend Server

Start the FastAPI application:

```bash
# Option A: From root using activated venv
PYTHONPATH=backend python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Option B: Direct venv python execution
PYTHONPATH=backend ./backend/venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Once running, the API will be live at `http://127.0.0.1:8000`.

---

## 🌐 API Documentation & Interactive Swagger UI

FastAPI provides built-in interactive UI pages to explore and test endpoints without needing a separate frontend:

- **Swagger UI (Interactive API Tester)**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **ReDoc Technical Documentation**: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

*Note: CORS middleware is configured (`allow_origins=["*"]`) in `app/main.py` for standard web client integrations.*

---

## 🧪 Automated Testing

Automated unit tests cover single bookings, recurring series, conflicts, back-to-back logic, series cancellations, timezone/DST transitions, and transactional rollbacks.

Run the test suite:

```bash
PYTHONPATH=backend ./backend/venv/bin/pytest -v
```

---

## 📋 Comprehensive Manual Test Suite (Swagger / API Testing)

Below are step-by-step scenarios to verify the application functionality manually via Swagger UI ([http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)).

---

### TEST 1 — Get Rooms
- **Endpoint**: `GET /rooms`
- **Expected**: `200 OK` returning available rooms list.

### TEST 2 — Get Users
- **Endpoint**: `GET /users`
- **Expected**: `200 OK` returning available user list.

### TEST 3 — Create Single Booking
- **Endpoint**: `POST /bookings`
- **Payload**:
  ```json
  {
    "room_id": "room-1",
    "user": "Alice1",
    "start_time": "2027-01-04T09:00:00",
    "end_time": "2027-01-04T10:00:00"
  }
  ```
- **Expected**: `200 OK` / `201 Created` with booking ID and `CONFIRMED` status.

### TEST 4 — Overlapping Booking Rejection
- **Endpoint**: `POST /bookings`
- **Payload**:
  ```json
  {
    "room_id": "room-1",
    "user": "Bob1",
    "start_time": "2027-01-04T09:30:00",
    "end_time": "2027-01-04T10:30:00"
  }
  ```
- **Expected**: `409 Conflict` (overlapping intervals are rejected).

### TEST 5 — Back-to-Back Booking Allowed
- **Endpoint**: `POST /bookings`
- **Payload**:
  ```json
  {
    "room_id": "room-1",
    "user": "Bob1",
    "start_time": "2027-01-04T10:00:00",
    "end_time": "2027-01-04T11:00:00"
  }
  ```
- **Expected**: `200 OK` (end time matching next start time is permitted).

### TEST 6 — Invalid Time Range
- **Endpoint**: `POST /bookings`
- **Payload**:
  ```json
  {
    "room_id": "room-1",
    "user": "Alice1",
    "start_time": "2027-01-05T12:00:00",
    "end_time": "2027-01-05T11:00:00"
  }
  ```
- **Expected**: `400 Bad Request`.

### TEST 7 — Equal Start and End Time
- **Endpoint**: `POST /bookings`
- **Payload**:
  ```json
  {
    "room_id": "room-1",
    "user": "Alice1",
    "start_time": "2027-01-05T12:00:00",
    "end_time": "2027-01-05T12:00:00"
  }
  ```
- **Expected**: `400 Bad Request` (zero duration rejected).

### TEST 8 — Create Recurring Booking
- **Endpoint**: `POST /bookings/recurring`
- **Payload**:
  ```json
  {
    "room_id": "room-2",
    "user": "Alice1",
    "start_time": "2027-02-01T09:00:00",
    "end_time": "2027-02-01T10:00:00",
    "repeat_rule": "weekly",
    "repeat_until": "2027-03-01",
    "timezone": "America/Denver"
  }
  ```
- **Expected**: `200 OK`, returning `created_count: 5`, `skipped_count: 0`, and a `series_id`.

### TEST 9 — Recurring Series with Conflict Skipping
1. Create single booking for `2027-04-12T09:00:00` to `10:00:00` on `room-1`.
2. Post recurring series from `2027-04-05` to `2027-05-03` weekly at `09:00`.
- **Expected**: `created_count: 4`, `skipped_count: 1` (Apr 12 slot skipped cleanly).

### TEST 10 — Same Time, Different Rooms
- Create booking for `room-1` from `09:00` to `10:00`.
- Create booking for `room-2` from `09:00` to `10:00`.
- **Expected**: Both succeed cleanly.

### TEST 11 — Denver DST / Wall-Clock Time Preservation
- **Endpoint**: `POST /bookings/recurring`
- **Payload**:
  ```json
  {
    "room_id": "room-2",
    "user": "Alice1",
    "start_time": "2026-10-26T09:00:00",
    "end_time": "2026-10-26T10:00:00",
    "repeat_rule": "weekly",
    "repeat_until": "2026-11-16",
    "timezone": "America/Denver"
  }
  ```
- **Expected**: All 4 instances generated strictly at `09:00 -> 10:00` local time despite the DST boundary shift.

### TEST 12 — Cancel Recurring Series
- **Endpoint**: `DELETE /series/{series_id}`
- **Expected**: `200 OK`. All associated future booking records updated to `status = CANCELLED`.

### TEST 13 — Re-use Cancelled Booking Slot
- Attempt single booking on a time slot previously cancelled in TEST 12.
- **Expected**: `200 OK` (cancelled bookings do not block new bookings).

---

## 🗄️ Database Verification (PostgreSQL)

Connect to PostgreSQL:

```bash
psql -U jayasankarr -h localhost -p 5432 -d RoomLoop
```

Verify tables and data:

```sql
\dt

SELECT COUNT(*) FROM users;
SELECT COUNT(*) FROM rooms;
SELECT COUNT(*) FROM recurring_series;
SELECT COUNT(*) FROM bookings;

-- Inspect booking instances
SELECT id, room_id, "user", start_time, end_time, status, series_id 
FROM bookings 
ORDER BY start_time;
```

---

## 🎯 Requirements Coverage Summary

| Requirement | Description | Verified By |
|---|---|---|
| **R1** | Transactional recurring creation | Automated tests & DB verification |
| **R2** | Skip conflicting recurring occurrences | Test 9 |
| **R3** | Preserve wall-clock time across DST | Test 11 |
| **R4** | Interval overlap & back-to-back logic | Tests 4, 5, 10 |
| **R5** | Room metadata & availability | Test 1 |
| **C1** | Naive local ISO timestamp output | Schema validation & Test 3 |
| **C2** | Room endpoint contract compatibility | Test 1 |
| **Series Management** | Series deletion & slot reuse | Tests 12, 13 |
