"""Keep original method excerpts intact. Only newly compiled procedures can be verified."""
from alembic import op
from app.models import SkillProcedure

revision = '0008'
down_revision = '0007'


def upgrade():
    SkillProcedure.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('技能与验证记录已保存，请使用迁移前备份恢复。')
