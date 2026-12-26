"""Index reusable video methods without sending saved material to a model."""
from alembic import op
from app.models import Skill
from app.skills import backfill

revision = '0007'
down_revision = '0006'


def upgrade():
    connection = op.get_bind()
    Skill.__table__.create(connection, checkfirst=True)
    backfill(connection)


def downgrade():
    raise RuntimeError('保留已提炼的 Skill，回退应用版本无需删表。')
