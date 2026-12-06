"""Append-only faculty review revisions with as-reviewed context snapshots."""
from alembic import op
import sqlalchemy as sa

revision='003'
down_revision='002'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('faculty_reviews',
        sa.Column('id',sa.String(),primary_key=True),
        sa.Column('interview_id',sa.String(),sa.ForeignKey('interviews.id'),nullable=False),
        sa.Column('reviewer_id',sa.String(),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('revision',sa.Integer(),nullable=False),sa.Column('payload',sa.JSON(),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('snapshot_sha256',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('interview_id','reviewer_id','revision',name='uq_faculty_review_revision'))
    op.create_index('ix_faculty_reviews_interview_id','faculty_reviews',['interview_id'])


def downgrade():
    op.drop_table('faculty_reviews')
