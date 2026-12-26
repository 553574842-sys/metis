"""Persist the skill decision independently of source knowledge."""
from alembic import op
from app.models import SkillReview

revision = '0009'
down_revision = '0008'


def upgrade():
    SkillReview.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('请使用升级前的备份还原。')
