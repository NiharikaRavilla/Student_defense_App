"""Voice records are independent of the copied project/interview schema."""
from sqlalchemy import String, ForeignKey, JSON, Float, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base


class Credential(Base):
    __tablename__='voice_credentials'
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'),primary_key=True)
    password_hash: Mapped[str]


class Consent(Base):
    __tablename__='voice_consents'
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'),primary_key=True)
    granted_at: Mapped[float]=mapped_column(Float)
    notice_version: Mapped[str]


class VoiceTurn(Base):
    __tablename__='voice_turns'
    __table_args__=(UniqueConstraint('session_id','question_id',name='uq_voice_turn_question'),UniqueConstraint('student_id','request_id',name='uq_voice_request'))
    id: Mapped[str]=mapped_column(String,primary_key=True)
    session_id: Mapped[str]=mapped_column(ForeignKey('interviews.id'),index=True)
    project_id: Mapped[str]=mapped_column(ForeignKey('projects.id'))
    student_id: Mapped[str]=mapped_column(ForeignKey('users.id'))
    question_id: Mapped[str]
    request_id: Mapped[str]
    question: Mapped[dict]=mapped_column(JSON)
    storage_key: Mapped[str]
    sha256: Mapped[str]
    duration: Mapped[float]=mapped_column(Float)
    mime_type: Mapped[str]
    submitted_at: Mapped[float]=mapped_column(Float)
    status: Mapped[str]
    transcript: Mapped[str]=mapped_column(default='')
    stt_provider: Mapped[str]=mapped_column(default='')
    stt_model: Mapped[str]=mapped_column(default='')
    error_code: Mapped[str]=mapped_column(default='')
    result: Mapped[dict]=mapped_column(JSON,default=dict)
    playback: Mapped[dict]=mapped_column(JSON,default=dict)
    # Older PostgreSQL databases still require this legacy column. Keep it empty;
    # faculty review behavior and API exposure have been removed.
    review_flags: Mapped[list]=mapped_column(JSON,default=list)


class AccessEvent(Base):
    __tablename__='voice_access_events'
    id: Mapped[str]=mapped_column(String,primary_key=True)
    actor_id: Mapped[str]
    target_id: Mapped[str]
    action: Mapped[str]
    timestamp: Mapped[float]=mapped_column(Float)
