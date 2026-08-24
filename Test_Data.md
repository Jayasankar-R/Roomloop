# RoomLoop Manual Test Cases & Test Data

This document contains manual test cases and test data to verify all functionality of the RoomLoop booking service via Swagger UI ([http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)) or API testing clients.

---

## 📋 Comprehensive Manual Test Suite (Swagger / API Testing)

### TEST 1 — Get Rooms
- **Endpoint**: `GET /rooms`
- **Expected**: `200 OK` returning available rooms list matching Constraint C2.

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
