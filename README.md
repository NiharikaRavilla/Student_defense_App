# Student Voice Defense — standalone ALIGN prototype

Clone this standalone project from [Student_defense_App](https://github.com/NiharikaRavilla/Student_defense_App):

```powershell
git clone https://github.com/NiharikaRavilla/Student_defense_App.git
cd Student_defense_App
```

Then follow **Fresh installation** below, using your clone directory in place of the original workspace path. Local credentials, student records, recordings, model weights and installed dependencies are excluded from Git. Assessment selection, six-answer completion and resume behavior are documented in [ASSESSMENT_FLOW_FIX.md](docs/ASSESSMENT_FLOW_FIX.md).

Audio troubleshooting: [silent-recording diagnosis, playback repair and resuming a failed answer](docs/AUDIO_REPAIR.md). The recorder now provides microphone selection, a live input meter, WAV preview and an explicit Play button. Failed transcriptions can be retaken without deleting prior audio; silent recordings are never converted into invented answers.

Question-generation quality repair: [root cause, fixes, synthetic before/after examples and new-upload testing instructions](docs/QUESTION_QUALITY_FIX.md). New questions pass source, wording, length, duplication and grounding checks. Insufficient context pauses for faculty review instead of showing a generic passage-analysis prompt. Existing historical records are preserved.

This is a separate application at `D:\OPT_Project\AI Interviewer\Student_Defense_App`. It does not import Python modules from, share a database with, or write to the existing `Code` application. Its frontend development proxy targets **8010**, never the original app on 8000.

**Student interviews are voice-only.** Questions appear in text and are spoken with browser speech synthesis. The student explicitly starts recording, stops, reviews/retakes audio, and submits it. Audio is saved privately before local Whisper transcription. The verbatim transcript enters the copied LangGraph evaluator and adaptive controller; students cannot edit it or submit typed answers. The next question is displayed/spoken automatically. Faculty can listen to recordings and inspect transcript, citations, grounding, evaluation and follow-up decisions. No final grade is assigned.

## Start on this workspace

After the one-time frontend build and local `base.en` Whisper model download, Docker Compose runs the app and PostgreSQL. Audio stays in the private local `runtime` folder.

```powershell
cd 'D:\OPT_Project\AI Interviewer\Student_Defense_App'
.\start.cmd
```

Open **http://127.0.0.1:8010**. Keep the terminal open; Ctrl+C stops the Compose stack. The original application can run independently on port 8000.

### First-time student accounts
In local mode, the app opens on the consent page. Enter a student ID and email, then accept the notice to continue. The student ID remains the application record key; the email is stored separately. Local identity entry does not verify either value, so only use this local setup in a trusted environment. Password sign-in and registration are disabled in local identity mode.

## Show the voice workflow

1. Enter a student ID and email on the consent page, then accept the notice. Use synthetic project material.
2. Open **NLP project defense · synthetic assignment**. Upload `examples/synthetic_nlp_report.md`. Wait for indexing.
3. Select **Begin / resume voice defense**. Read the displayed question and listen. If autoplay is blocked, select **Replay Question**. Mute is available; readable question text is always present.
4. Select **Start Recording** and explicitly allow microphone access. Answer verbally. Question speech is cancelled and allowed to settle before recording starts.
5. Select **Stop Recording**. Listen to the preview, optionally retake, then select **Submit Audio Answer**. No written interview answer is requested or accepted.
6. Wait for transcription/evaluation. Complete all six spoken answers. Questions use only the selected report. Leaving early keeps submitted answers available through Resume; closing the browser does not complete the assessment.
7. Sign out to return to the consent page. Re-enter the same student ID and email to reopen that student's workspace and saved sessions.

If processing fails, the audio remains saved. Reload/open the session and select **Retry saved audio processing**. Once transcribed, retries reuse the original saved transcript. The student can flag transcription errors for faculty rather than rewriting the assessment answer. Recording drafts not submitted are intentionally browser-memory only and are lost on refresh.

## What is real and what is synthetic

- Default **STT_PROVIDER=whisper** runs actual Faster-Whisper `base.en` on the local CPU with INT8. No transcription API or API key is required. The model is downloaded in an explicit setup step; runtime loading uses `local_files_only=True`.
- Default **LLM_PROVIDER=test** reuses the labeled deterministic development evaluator/question generator. It demonstrates the workflow but cannot assess real conceptual accuracy. No paid inference was performed for this implementation.
- `STT_PROVIDER=synthetic` is for automated fixtures only. It decodes marker WAV fixtures, not human speech, and deliberately rejects ordinary microphone recordings. Do not use that setting for a spoken demo.
- The copied OpenAI provider remains available for a **separately authorized synthetic experiment** by configuring this app's own `.env`. It requires a key and `ALLOW_EXTERNAL_PROCESSING=true`. Do not copy the original app's `.env`. Enabling OpenAI sends project text/transcripts to that external service. Explicit authorization and budget are required before running paid calls.
- `SYNTHETIC_ONLY=false` is rejected. Real student collection is not enabled. Dr. Gupta must confirm the IRB determination, institutional security review and permitted deployment arrangements before expanding this guard, provisioning real accounts or enabling research exports.

## Fresh installation

Docker Desktop, Node/npm, a microphone, and an up-to-date browser are required to run the local Compose setup. Python 3.11+ is only needed for host-side development tools and tests. Microphone capture works on localhost; use **HTTPS** anywhere else.

```powershell
cd 'D:\OPT_Project\AI Interviewer\Student_Defense_App'
Copy-Item .env.example .env
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
docker compose build app
docker compose run --rm app python scripts/download_model.py
.\start.cmd
```

`scripts/download_model.py` downloads free model weights into `runtime/models`. It is the only intentional model-download step. Model weights, audio, transcripts, cookies, and databases are not committed. CPU transcription speed depends on hardware and answer length; no real-time latency guarantee is made.

For development, `npm.cmd run dev` in `frontend` serves port 5174 and proxies this app's API on 8010. On Linux/macOS use `.venv/bin/python`, `npm`, and `cp` equivalents. Browser synthesis is configurable with `TTS_PROVIDER=browser` or `none`; it prefers an installed local English voice. Browser/OS voice availability and whether a selected voice uses a network service vary. Choose an installed local voice for a local-only deployment; speech failure leaves readable text and Replay controls.

## PostgreSQL and private audio

The local Compose setup runs PostgreSQL + pgvector in Docker with a named persistent volume. The app container runs the Alembic migrations at startup and stores recordings under the host-mounted, Git-ignored `runtime/private-audio` folder. The database service is only exposed on the private Compose network. The migration chain includes the original schema, voice records, and the optional user email field; the student ID remains the user primary key. PostgreSQL databases must have a dedicated name starting with `student_defense`; paths into the original `Code` directory are rejected by startup/migration guards.

The local `.env.example` contains a local-only PostgreSQL password. Change it if other people can access the machine. `start.cmd` builds and runs the local Compose stack after the frontend and Whisper model setup above. The named database volume and host audio/model files persist when containers stop; removing the volume deletes the PostgreSQL data.

Raw audio is **not stored in database rows**. `PrivateLocalStore` implements the storage adapter protocol with generated keys under `runtime/private-audio`; there is no public static mount. Only authorized owners and course faculty can stream recordings. Browser cookies authorize protected audio requests. Audio reads, transcript reads, consent, evaluation, flags and deletion create access events. Restrict the runtime directory using your OS account/NTFS permissions; the app uses restrictive POSIX modes where supported. This is not a substitute for institutionally reviewed encrypted storage, key management and production identity.

Limits: decoded audio 0.1–300 seconds, 20 MB per answer; file headers/decoding are checked. Supported browser containers include WebM/Opus, Ogg, MP4 and WAV. Storage retention defaults to 30 days. Schedule this command daily through Task Scheduler/cron:

```powershell
.\.venv\Scripts\python -m scripts.retention
```

It deletes expired **audio**, retaining transcripts/history for authorized review, and logs the deletion. Authorized users may also `DELETE /api/voice/turns/{id}/audio`. Broader transcript/database retention and deletion must be set by institutional policy before pilot use; no research export is enabled in the voice API. The copied faculty-review export is an instructor-only operational review export, not a de-identified research dataset. Audio files are not publicly accessible; backups must follow the same restrictions.

## Tests and synthetic demonstration

```powershell
.\.venv\Scripts\python -m pytest backend/tests -q
.\.venv\Scripts\python -m scripts.demo
.\.venv\Scripts\python scripts/verify_original.py
.\.venv\Scripts\python -m alembic check
cd frontend
npm.cmd test
npm.cmd run build
```

`scripts.demo` uses actual API routes, generated synthetic PCM WAVs, deterministic STT/TTS metadata, private storage, the retrieval pipeline, and LangGraph. It creates a completed voice session available in the faculty UI and saves `runtime/synthetic-demo.json`. It does **not** claim marker tones are natural speech. Local Whisper was separately exercised on a public speech sample, with output in `runtime/whisper-validation.txt`.

Frontend tests mock standards-based microphone/MediaRecorder/TTS APIs. They cover explicit permission, denial/missing/unsupported input, start/stop, track cleanup, preview, retake, exact question playback, mute/replay, upload-before-processing and fallback. They do not replace a hands-on browser/microphone accessibility review. No browser-control tool was available for visual inspection in this session.

## Boundaries and next checks

Run **one backend worker**: mutation and model locks serialize processing. Background job queues, multi-worker locking and load testing are later work. Audio-processing requests are synchronous but saved state survives interrupted requests/server restarts. Login/notice is synthetic; production SSO, approved consent language, encrypted object storage and research de-identification are pending. Completion requires six processed answers; unsupported question generation pauses for faculty review. There is no timer job that records or submits speech automatically.

The browser has no typed-answer controls and the standalone backend removes the old written-answer, role-switch login, reflection-writing and manual-finish endpoints. Review flags are text metadata, not editable transcripts. Faculty retain grading authority.

See [reuse map](docs/REUSE.md) and [verification record](docs/VERIFICATION.md). The original app is untouched; verify its 169 source/configuration/database fingerprints with the command above.
