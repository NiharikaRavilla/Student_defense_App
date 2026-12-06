# Reused and new implementation

Source: read-only snapshot of `../Code` taken December 2, 2026. `source-fingerprints.json` records SHA-256 fingerprints, including original `.env` and database **hashes only**, never their content. Verification reads the source without writing it. No secrets, runtime records, dependencies, or Git metadata were copied.

## Copied without changing their logic

**Subsequent question-quality repair:** the original copy lineage below remains accurate, but `documents.py`, `engine.py`, `providers.py`, `schemas.py`, `retrieval.py` and `sufficiency.py` have now been changed **only in this standalone app** to fix source normalization, project profiles and validated project-specific generation. See `QUESTION_QUALITY_FIX.md` for the exact changes. Authentication, audio recording/storage, transcription and the response evaluator were retained. No changes were made in `../Code`.

- `backend/documents.py`, `experimental_chunking.py`: extraction, chunking, source attribution.
- `backend/retrieval.py`, `retrieval_options.py`, `sufficiency.py`: project/course-scoped vector search, evidence sufficiency, grounding.
- `backend/engine.py`: explicit LangGraph state, evaluation, coverage, follow-up policy, completion.
- `backend/providers.py`, `schemas.py`: typed LLM/test providers and rubric contracts.
- Faculty review, metrics, trace and validation helpers: retained to support instructor inspection.
- Base database entities/migrations and synthetic NLP example: reused in a new database.

## Adapted only in this copy

- `backend/main.py`: isolated configuration/database, seeded assignment, student-authorized report upload, hidden student evaluator responses, voice route integration. Written-answer and public role-switch routes removed.
- `backend/db.py`: standalone SQLite fallback. Existing normalized models retained.
- Migration environment: original-database guards and voice model registration.
- Build/test config: copied toolchain; frontend proxy corrected to 8010/5174.

## New

- `voice.py`: password/cookie login, consent, durable audio submission, STT/evaluation retry boundaries, faculty/owner streaming, flags, access logging, deletion.
- `audio.py`: private storage protocol/local adapter; offline Faster-Whisper adapter; deterministic PCM fixture adapter; decoded-duration limits.
- `voice_models.py` + migration 004: credential, consent, turn/media provenance, review flags and access events.
- Entire React interface: spoken question + microphone workflow, browser TTS abstraction, audio review/retake, no typed answers, faculty review.
- Dedicated setup/start/model-download/retention/demo/verification scripts and automated tests.

TTS playback metadata is best-effort browser-reported operational data, not proof that a student heard a question. Question text, original audio, unedited STT transcript, citations and decision outputs remain separately identifiable in each stored turn. Human transcription flags do not mutate transcripts.
