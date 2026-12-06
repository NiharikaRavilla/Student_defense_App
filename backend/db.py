import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, String, ForeignKey, JSON, Text, DateTime, Float, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool
from pgvector.sqlalchemy import Vector


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    role: Mapped[str]


class Course(Base):
    __tablename__ = 'courses'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    instructor_id: Mapped[str] = mapped_column(ForeignKey('users.id'))


class Project(Base):
    __tablename__ = 'projects'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str]
    course_id: Mapped[str] = mapped_column(ForeignKey('courses.id'), index=True)
    student_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    rubric: Mapped[list] = mapped_column(JSON)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    embedding_provider: Mapped[str] = mapped_column(default='')


class Artifact(Base):
    __tablename__ = 'artifacts'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    filename: Mapped[str]
    digest: Mapped[str]
    content: Mapped[bytes]
    extraction: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Chunk(Base):
    __tablename__ = 'chunks'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    artifact_id: Mapped[str] = mapped_column(ForeignKey('artifacts.id'))
    source: Mapped[str]
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list] = mapped_column(JSON().with_variant(Vector(256), 'postgresql'))
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PipelineEvent(Base):
    __tablename__ = 'pipeline_events'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    operation: Mapped[str]
    stage: Mapped[str]
    filename: Mapped[str]
    error_code: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Interview(Base):
    __tablename__ = 'interviews'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    student_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    status: Mapped[str] = mapped_column(default='active')
    state: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Reflection(Base):
    __tablename__ = 'reflections'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    interview_id: Mapped[str] = mapped_column(ForeignKey('interviews.id'), unique=True)
    text: Mapped[str] = mapped_column(Text)
    revision: Mapped[str] = mapped_column(Text)


class FacultyReview(Base):
    __tablename__ = 'faculty_reviews'
    __table_args__ = (UniqueConstraint('interview_id','reviewer_id','revision',name='uq_faculty_review_revision'),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    interview_id: Mapped[str] = mapped_column(ForeignKey('interviews.id'), index=True)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    revision: Mapped[int]
    payload: Mapped[dict] = mapped_column(JSON)
    snapshot: Mapped[dict] = mapped_column(JSON)
    snapshot_sha256: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AuthSession(Base):
    __tablename__ = 'auth_sessions'
    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    expires_at: Mapped[float] = mapped_column(Float)


def database(url=None):
    url = url or os.getenv('DATABASE_URL', 'sqlite:///./runtime/student-defense.db')
    options = {'connect_args': {'check_same_thread': False}} if url.startswith('sqlite') else {}
    if url == 'sqlite://':
        options['poolclass'] = StaticPool
    engine = create_engine(url, **options)
    if url.startswith('sqlite'):
        from sqlalchemy import event
        @event.listens_for(engine, 'connect')
        def foreign_keys(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
    return engine, sessionmaker(engine, expire_on_commit=False)
