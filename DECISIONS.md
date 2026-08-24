# DECISIONS.md — RoomLoop Booking Core Submission

## 1. REST API vs CLI Architectural Choice
- **Decision**: Built as a lightweight **REST API using FastAPI**.
- **Justification**: RoomLoop needs to be consumed by external tools (e.g. facilities dashboard, nightly reporting scripts). FastAPI provides built-in Swagger (`/docs`) for manual evaluation, automatic OpenAPI schema generation, fast async support, and simple Pydantic request validation out of the box.

---

## 2. Technical Decisions & Assumptions (Where Brief Was Ambiguous)

- **Database Engine & Persistence**:
  - Chosen **PostgreSQL** with SQLAlchemy ORM and Alembic migrations.
  - Used integer/string union for `room_id` to maintain compatibility with both integer-based prototype IDs (from Constraint C2) and string room identifiers.
- **Series Cancellation Strategy (Office Manager Pain Point)**:
  - Added `DELETE /series/{series_id}` endpoint.
  - By default, cancellation marks **future instances** (`start_time >= now`) as `CANCELLED`, leaving past booking audit logs intact while immediately freeing up future room availability (Requirement R4 & Office Manager request).
- **Timezone & DST Boundary Preservation (R3 & Denver Issue)**:
  - Used Python's standard `zoneinfo` module to construct occurrences directly in local wall-clock time rather than converting to UTC and shifting back by fixed offsets.
  - This solves the Denver winter time bug mentioned in the Office Manager notes, ensuring recurring meetings consistently stay at 09:00 AM local time across DST transitions.
- **Recurring Booking Contract & Request Validation**:
  - The API schema uses `weekly_repeat: bool` (defaulting to `True`) to control weekly recurrence generation.
  - Strict Pydantic v2 request validation (`extra="forbid"`) is enforced on all API request schemas (`SingleBookingRequest`, `RecurringBookingRequest`, `UserCreate`, `RoomCreate`). Any unrecognized or legacy fields (such as `repeat_rule: "weekly"`) are rejected with `HTTP 422 Unprocessable Entity` rather than being silently ignored.
- **Database Concurrency & Race Guard (Pessimistic Room Locking)**:
  - Added `SELECT ... FOR UPDATE` (`with_for_update()`) when fetching the `Room` row at the start of booking creation (`create_single_booking` and `create_recurring_booking`).
  - Locking the parent `Room` row serializes all concurrent booking attempts for that specific room at the PostgreSQL database level.
  - This eliminates double-booking race conditions even when no prior booking rows exist for the requested timeframe.
- **Naive ISO Timestamp Formatting (Constraint C1)**:
  - Formatted API output strings as naive ISO format without UTC offset (e.g., `2026-07-02T09:00:00`) to ensure 100% compatibility with nightly reporting jobs.

---

## 3. PM Clarification Questions Before Shipping

1. **Sequential Room Numbering (`R5`) vs Dynamic Room Metadata**:
   - *Question*: Should room allocation automatically pick the next sequential room (1 to N) if a requested room is busy, or should availability checks remain strict per requested `room_id`?
2. **Cancelled Bookings Visibility in Dashboard**:
   - *Question*: Should `GET /bookings` filter out `CANCELLED` bookings by default, or should we include a `status` query parameter?
3. **Modifying an Existing Recurring Series**:
   - *Question*: Should users be allowed to change the time/room of an ongoing recurring series, or should they cancel the remaining series and re-create a new one?

---

## 4. AI Tool Usage & Corrections

- **Where AI Helped**:
  - Writing boilerplate Pydantic schema validation models.
  - Generating candidate weekly recurrence dates with `zoneinfo`.
  - Creating pytest mock client cases for edge case combinations.
- **What AI Got Wrong & Was Corrected**:
  - *Initial Timezone Handling*: AI originally used fixed UTC offset calculations (`timedelta(hours=-7)`), which failed during Daylight Saving Time shifts (e.g., Mountain Standard vs. Mountain Daylight Time). Corrected to use `zoneinfo.ZoneInfo` for wall-clock occurrence generation.
  - *Response Schema Mismatch*: AI added unnecessary fields to `GET /rooms`. Corrected `RoomResponse` schema to strictly return `id`, `name`, and `capacity` matching Constraint C2.

---

## 5. Deliberate Omissions & Next Steps

- **Deliberately Omitted**:
  - Full OAuth2 / JWT authentication (kept simple with user parameter string for assessment scope).
  - Rate limiting & Redis distributed lock concurrency guards.
- **What I Would Do Next**:
  1. Add Redis-based distributed lock (`redlock`) around room booking slots during high concurrency.
  2. Implement OAuth2 user authentication and authorization header verification.
  3. Implement webhook event notifications when a room series gets cancelled.
