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

## 📋 Manual Test Suite & Verification

Detailed step-by-step manual test cases, API payloads, expected status codes, and PostgreSQL verification queries are documented separately in [**Test_Data.md**](file:///Users/jayasankarr/Roomloop/Test_Data.md).

---

## 🎯 Requirements Coverage Summary

| Requirement | Description | Verified By |
|---|---|---|
| **R1** | Transactional recurring creation | Automated tests & DB verification |
| **R2** | Skip conflicting recurring occurrences | Test_Data.md (Test 9) |
| **R3** | Preserve wall-clock time across DST | Test_Data.md (Test 11) |
| **R4** | Interval overlap & back-to-back logic | Test_Data.md (Tests 4, 5, 10) |
| **R5** | Room metadata & availability | Test_Data.md (Test 1) |
| **C1** | Naive local ISO timestamp output | Schema validation & Test 3 |
| **C2** | Room endpoint contract compatibility | Test_Data.md (Test 1) |
| **Series Management** | Series deletion & slot reuse | Test_Data.md (Tests 12, 13) |
