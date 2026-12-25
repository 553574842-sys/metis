"""Hook Lab viral breakdown derived from existing analysis segments."""
from alembic import op
from app.models import HookLabAnalysis

revision = '0006'
down_revision = '0005'


def upgrade():
    HookLabAnalysis.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('保留爆款拆解记录；回退应用版本无需删表。')
