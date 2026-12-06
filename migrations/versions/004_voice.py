"""Standalone-only voice persistence. Does not run against the original app."""
from alembic import op
import sqlalchemy as sa
revision='004_voice'
down_revision='003'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('voice_credentials',sa.Column('user_id',sa.String(),sa.ForeignKey('users.id'),primary_key=True),sa.Column('password_hash',sa.String(),nullable=False))
    op.create_table('voice_consents',sa.Column('user_id',sa.String(),sa.ForeignKey('users.id'),primary_key=True),sa.Column('granted_at',sa.Float(),nullable=False),sa.Column('notice_version',sa.String(),nullable=False))
    cols=[sa.Column('id',sa.String(),primary_key=True),sa.Column('session_id',sa.String(),sa.ForeignKey('interviews.id'),nullable=False),sa.Column('project_id',sa.String(),sa.ForeignKey('projects.id'),nullable=False),sa.Column('student_id',sa.String(),sa.ForeignKey('users.id'),nullable=False)]
    for name in ['question_id','request_id','storage_key','sha256','mime_type','status','transcript','stt_provider','stt_model','error_code']:
        cols.append(sa.Column(name,sa.String(),nullable=False))
    for name in ['duration','submitted_at']:cols.append(sa.Column(name,sa.Float(),nullable=False))
    for name in ['question','result','playback','review_flags']:cols.append(sa.Column(name,sa.JSON(),nullable=False))
    op.create_table('voice_turns',*cols,sa.UniqueConstraint('session_id','question_id',name='uq_voice_turn_question'),sa.UniqueConstraint('student_id','request_id',name='uq_voice_request'))
    op.create_index('ix_voice_turns_session_id','voice_turns',['session_id'])
    op.create_table('voice_access_events',sa.Column('id',sa.String(),primary_key=True),sa.Column('actor_id',sa.String(),nullable=False),sa.Column('target_id',sa.String(),nullable=False),sa.Column('action',sa.String(),nullable=False),sa.Column('timestamp',sa.Float(),nullable=False))

def downgrade():
    for table in ['voice_access_events','voice_turns','voice_consents','voice_credentials']:op.drop_table(table)
