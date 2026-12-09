"""Add optional email to users while retaining student ID as the primary key."""
from alembic import op
import sqlalchemy as sa

revision='005_user_email'
down_revision='004_voice'
branch_labels=None
depends_on=None


def upgrade():
    op.add_column('users', sa.Column('email', sa.String(), nullable=True))
    op.create_index('ix_users_email', 'users', ['email'], unique=True)


def downgrade():
    op.drop_index('ix_users_email', table_name='users')
    op.drop_column('users', 'email')
