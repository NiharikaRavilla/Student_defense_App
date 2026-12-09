"""Add Cognito identity mapping and migrate existing Cognito student keys."""
import re

from sqlalchemy import select, update

from .db import AuthSession, Course, Interview, Project, User
from .voice_models import AccessEvent, Consent, Credential, VoiceTurn


_STUDENT_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,79}\Z")


def rekey_cognito_user(db, user: User, student_id: str) -> User:
    """Move a Cognito user's references from the old key to the consented student ID."""
    student_id = student_id.strip().lower()
    if not _STUDENT_ID.fullmatch(student_id):
        raise ValueError("Invalid student ID")
    if user.id == student_id:
        user.name = student_id
        return user
    existing = db.get(User, student_id)
    if existing:
        raise ValueError("That student ID is already linked to another app account.")

    old_id = user.id
    old_sub = user.cognito_sub or old_id
    old_email = user.email
    # Release both unique values before inserting the replacement primary key.
    user.email = None
    user.cognito_sub = None
    db.flush()
    replacement = User(id=student_id, name=student_id, role=user.role,
                       email=old_email, cognito_sub=old_sub)
    db.add(replacement)
    db.flush()

    references = (
        (Course, Course.instructor_id),
        (Project, Project.student_id),
        (Interview, Interview.student_id),
        (AuthSession, AuthSession.user_id),
        (Credential, Credential.user_id),
        (Consent, Consent.user_id),
        (VoiceTurn, VoiceTurn.student_id),
    )
    for model, column in references:
        db.execute(update(model).where(column == old_id).values({column.key: student_id}))
    db.execute(update(AccessEvent).where(AccessEvent.actor_id == old_id).values(actor_id=student_id))
    db.execute(update(AccessEvent).where(AccessEvent.target_id == old_id).values(target_id=student_id))
    db.delete(user)
    db.flush()
    return replacement


def migrate_legacy_cognito_users(Session, auth_mode: str) -> list[tuple[str, str]]:
    """Map Cognito subjects and saved student IDs for records from the old schema."""
    if auth_mode != "cognito":
        return []
    with Session.begin() as db:
        legacy = db.scalars(select(User).where(
            User.role == "student", User.email.is_not(None), User.cognito_sub.is_(None)
        )).all()
        for user in legacy:
            old_id = user.id
            consent = db.get(Consent, old_id)
            user.cognito_sub = old_id
            db.flush()
            if not consent:
                # Pre-consent accounts have no student ID yet; the consent endpoint
                # will assign their primary key when the student provides it.
                continue
            student_id = user.name.strip().lower()
            if not _STUDENT_ID.fullmatch(student_id):
                raise RuntimeError(f"Cannot migrate Cognito account {old_id}: invalid saved student ID")
            if student_id != old_id:
                rekey_cognito_user(db, user, student_id)
    with Session() as db:
        return db.execute(select(User.cognito_sub, User.id).where(
            User.cognito_sub.is_not(None), User.id != User.cognito_sub
        )).all()
