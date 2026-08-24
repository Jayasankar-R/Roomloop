"""change_room_id_to_integer

Revision ID: 28b72dc0b795
Revises: 310b0a107b81
Create Date: 2026-08-24 10:28:56.968046

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '28b72dc0b795'
down_revision: Union[str, Sequence[str], None] = '310b0a107b81'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema using explicit column casting and foreign key dropping/re-adding."""
    # 1. Drop existing Foreign Key constraints referencing rooms(id)
    op.drop_constraint('bookings_room_id_fkey', 'bookings', type_='foreignkey')
    op.drop_constraint('recurring_series_room_id_fkey', 'recurring_series', type_='foreignkey')

    # 2. Update existing string values in rooms, bookings, and recurring_series to valid integer representations
    # e.g., 'room-1' -> 1, 'room-2' -> 2, 'room-3' -> 3
    op.execute("UPDATE rooms SET id = regexp_replace(id, '^room-', '') WHERE id LIKE 'room-%'")
    op.execute("UPDATE bookings SET room_id = regexp_replace(room_id, '^room-', '') WHERE room_id LIKE 'room-%'")
    op.execute("UPDATE recurring_series SET room_id = regexp_replace(room_id, '^room-', '') WHERE room_id LIKE 'room-%'")

    # 3. Alter columns to INTEGER using explicit USING clause
    op.execute("ALTER TABLE rooms ALTER COLUMN id TYPE INTEGER USING id::integer")
    op.execute("ALTER TABLE bookings ALTER COLUMN room_id TYPE INTEGER USING room_id::integer")
    op.execute("ALTER TABLE recurring_series ALTER COLUMN room_id TYPE INTEGER USING room_id::integer")

    # 4. Set up sequence for rooms.id autoincrement in PostgreSQL
    op.execute("CREATE SEQUENCE IF NOT EXISTS rooms_id_seq OWNED BY rooms.id")
    op.execute("ALTER TABLE rooms ALTER COLUMN id SET DEFAULT nextval('rooms_id_seq')")
    op.execute("SELECT setval('rooms_id_seq', COALESCE((SELECT MAX(id) FROM rooms), 1))")

    # 5. Re-create foreign key constraints referencing integer rooms.id
    op.create_foreign_key('bookings_room_id_fkey', 'bookings', 'rooms', ['room_id'], ['id'])
    op.create_foreign_key('recurring_series_room_id_fkey', 'recurring_series', 'rooms', ['room_id'], ['id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('bookings_room_id_fkey', 'bookings', type_='foreignkey')
    op.drop_constraint('recurring_series_room_id_fkey', 'recurring_series', type_='foreignkey')

    op.execute("ALTER TABLE rooms ALTER COLUMN id DROP DEFAULT")
    op.execute("DROP SEQUENCE IF EXISTS rooms_id_seq")

    op.execute("ALTER TABLE rooms ALTER COLUMN id TYPE VARCHAR USING id::varchar")
    op.execute("ALTER TABLE bookings ALTER COLUMN room_id TYPE VARCHAR USING room_id::varchar")
    op.execute("ALTER TABLE recurring_series ALTER COLUMN room_id TYPE VARCHAR USING room_id::varchar")

    op.create_foreign_key('bookings_room_id_fkey', 'bookings', 'rooms', ['room_id'], ['id'])
    op.create_foreign_key('recurring_series_room_id_fkey', 'recurring_series', 'rooms', ['room_id'], ['id'])
