"""Initial milestone schema; keep this snapshot independent of future model changes."""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    pg = op.get_bind().dialect.name == 'postgresql'
    if pg:
        op.execute('CREATE EXTENSION IF NOT EXISTS vector')
    op.create_table('users', sa.Column('id',sa.String(),primary_key=True),sa.Column('name',sa.String(),nullable=False),sa.Column('role',sa.String(),nullable=False))
    op.create_table('courses',sa.Column('id',sa.String(),primary_key=True),sa.Column('name',sa.String(),nullable=False),sa.Column('instructor_id',sa.String(),sa.ForeignKey('users.id'),nullable=False))
    op.create_table('projects',sa.Column('id',sa.String(),primary_key=True),sa.Column('title',sa.String(),nullable=False),sa.Column('course_id',sa.String(),sa.ForeignKey('courses.id'),nullable=False),sa.Column('student_id',sa.String(),sa.ForeignKey('users.id'),nullable=False),sa.Column('rubric',sa.JSON(),nullable=False),sa.Column('profile',sa.JSON(),nullable=False),sa.Column('embedding_provider',sa.String(),nullable=False))
    for col in ['course_id','student_id']:
        op.create_index(f'ix_projects_{col}','projects',[col])
    op.create_table('artifacts',sa.Column('id',sa.String(),primary_key=True),sa.Column('project_id',sa.String(),sa.ForeignKey('projects.id'),nullable=False),sa.Column('filename',sa.String(),nullable=False),sa.Column('digest',sa.String(),nullable=False),sa.Column('content',sa.LargeBinary(),nullable=False))
    op.create_index('ix_artifacts_project_id','artifacts',['project_id'])
    op.create_table('chunks',sa.Column('id',sa.String(),primary_key=True),sa.Column('project_id',sa.String(),sa.ForeignKey('projects.id'),nullable=False),sa.Column('artifact_id',sa.String(),sa.ForeignKey('artifacts.id'),nullable=False),sa.Column('source',sa.String(),nullable=False),sa.Column('text',sa.Text(),nullable=False),sa.Column('embedding',Vector(256) if pg else sa.JSON(),nullable=False))
    op.create_index('ix_chunks_project_id','chunks',['project_id'])
    op.create_table('interviews',sa.Column('id',sa.String(),primary_key=True),sa.Column('project_id',sa.String(),sa.ForeignKey('projects.id'),nullable=False),sa.Column('student_id',sa.String(),sa.ForeignKey('users.id'),nullable=False),sa.Column('status',sa.String(),nullable=False),sa.Column('state',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    for col in ['project_id','student_id']:
        op.create_index(f'ix_interviews_{col}','interviews',[col])
    op.create_table('reflections',sa.Column('id',sa.String(),primary_key=True),sa.Column('interview_id',sa.String(),sa.ForeignKey('interviews.id'),nullable=False,unique=True),sa.Column('text',sa.Text(),nullable=False),sa.Column('revision',sa.Text(),nullable=False))
    op.create_table('auth_sessions',sa.Column('token_hash',sa.String(),primary_key=True),sa.Column('user_id',sa.String(),sa.ForeignKey('users.id'),nullable=False),sa.Column('expires_at',sa.Float(),nullable=False))


def downgrade():
    for name in ['auth_sessions','reflections','interviews','chunks','artifacts','projects','courses','users']:
        op.drop_table(name)
