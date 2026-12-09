"""Store Cognito's stable subject separately from the student ID."""
from alembic import op
import sqlalchemy as sa


revision = '006_cognito_sub'
down_revision = '005_user_email'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('cognito_sub', sa.String(), nullable=True))
    op.create_index('ix_users_cognito_sub', 'users', ['cognito_sub'], unique=True)


def downgrade():
    op.drop_index('ix_users_cognito_sub', table_name='users')
    op.drop_column('users', 'cognito_sub')
