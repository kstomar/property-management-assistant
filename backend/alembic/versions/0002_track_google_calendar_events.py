"""Track which Google Calendar holds each booking, and the last sync error"""

from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('properties', sa.Column('google_calendar_error', sa.Text(), nullable=True))
    op.add_column('bookings', sa.Column('google_event_calendar_id', sa.String(length=300), nullable=True))
    # Until now every event was in the property's current calendar.
    op.execute(
        "UPDATE bookings SET google_event_calendar_id = properties.google_calendar_id FROM properties "
        "WHERE properties.id = bookings.property_id AND bookings.status != 'cancelled' "
        "AND NOT bookings.google_sync_pending"
    )


def downgrade() -> None:
    op.drop_column('bookings', 'google_event_calendar_id')
    op.drop_column('properties', 'google_calendar_error')
