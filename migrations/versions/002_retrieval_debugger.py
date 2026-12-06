"""Persist extraction provenance and safe, project-scoped pipeline failures."""
from alembic import op
import sqlalchemy as sa

revision = '002'
down_revision = '001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('artifacts', sa.Column('extraction', sa.JSON(), nullable=True))
    op.add_column('chunks', sa.Column('details', sa.JSON(), nullable=True))
    op.create_table('pipeline_events',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('project_id', sa.String(), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('operation', sa.String(), nullable=False), sa.Column('stage', sa.String(), nullable=False),
        sa.Column('filename', sa.String(), nullable=False), sa.Column('error_code', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_pipeline_events_project_id', 'pipeline_events', ['project_id'])


def downgrade():
    op.drop_table('pipeline_events')
    op.drop_column('chunks', 'details')
    op.drop_column('artifacts', 'extraction')
