"""Official text provenance and resumable favorites."""
from alembic import op
from app.models import WorkTextSource, FavoriteSync, FavoriteReceipt
revision = '0005'
down_revision = '0004'
def upgrade():
    for model in (WorkTextSource, FavoriteSync, FavoriteReceipt):
        model.__table__.create(op.get_bind(), checkfirst=True)
def downgrade():
    raise RuntimeError('保留文本来源及同步记录，回退应用无需删表。')
