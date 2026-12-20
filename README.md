# Student Voice Defense — standalone ALIGN prototype

Clone this standalone project from [Student_defense_App](https://github.com/NiharikaRavilla/Student_defense_App):

```powershell
git clone https://github.com/NiharikaRavilla/Student_defense_App.git
cd Student_defense_App
```

Then follow **Fresh installation** below, using your clone directory in place of the original workspace path. Local credentials, student records, recordings, model weights and installed dependencies are excluded from Git.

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

1. Enter a student ID and email on the consent page, then accept the notice.
2. Open the project defense workspace, upload a project report, and wait for indexing.
3. Select **Begin / resume voice defense**. Read the displayed question and listen. If autoplay is blocked, select **Replay Question**. Mute is available; readable question text is always present.
4. Select **Start Recording** and explicitly allow microphone access. Answer verbally. Question speech is cancelled and allowed to settle before recording starts.
5. Select **Stop Recording**. Listen to the preview, optionally retake, then select **Submit Audio Answer**. No written interview answer is requested or accepted.
6. Wait for transcription/evaluation. Complete all six spoken answers. Questions use only the selected report. Leaving early keeps submitted answers available through Resume; closing the browser does not complete the assessment.
7. Sign out to return to the consent page. Re-enter the same student ID and email to reopen that student's workspace and saved sessions.

If processing fails, the audio remains saved. Reload/open the session and select **Retry saved audio processing**. Once transcribed, retries reuse the original saved transcript. The student can flag transcription errors for faculty rather than rewriting the assessment answer. Recording drafts not submitted are intentionally browser-memory only and are lost on refresh.

## What is real and what is synthetic

- Local mode uses **STT_PROVIDER=whisper**, **STT_MODEL=base.en**, and **STT_DEVICE=cpu** for Faster-Whisper. Deployment uses **STT_PROVIDER=openai** and **STT_MODEL=gpt-transcribe**; it sends each saved recording to OpenAI’s file-transcription API using the server-side `OPENAI_API_KEY`.
- **LLM_PROVIDER=openai** is required for document analysis, question drafting, grounding verification, answer evaluation and embeddings. Provide a server-side `OPENAI_API_KEY`; there is no deterministic application fallback. Project text and student transcripts are sent to OpenAI for these calls.
- Local Whisper transcription runs on the server. Deployment transcription and the LLM interview calls use OpenAI and may incur API charges.

## Fresh installation

Docker Desktop, Node/npm, a microphone, and an up-to-date browser are required to run the local Compose setup. Python 3.11+ is only needed for host-side development tools. Microphone capture works on localhost; use **HTTPS** anywhere else.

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

For local Whisper, `scripts/download_model.py` downloads model weights into `runtime/models`; deployment transcription uses the OpenAI API and does not need those weights. Model weights, audio, transcripts, cookies, and databases are not committed. CPU transcription speed depends on hardware and answer length; no real-time latency guarantee is made.

For development, `npm.cmd run dev` in `frontend` serves port 5174 and proxies this app's API on 8010. On Linux/macOS use `.venv/bin/python`, `npm`, and `cp` equivalents. Browser synthesis is configurable with `TTS_PROVIDER=browser` or `none`; it prefers an installed local English voice. Browser/OS voice availability and whether a selected voice uses a network service vary. Choose an installed local voice for a local-only deployment; speech failure leaves readable text and Replay controls.

## PostgreSQL and private audio

The app creates its database tables from the current SQLAlchemy models at startup. This branch is for a fresh database and does not upgrade an existing schema. The local Compose setup uses PostgreSQL + pgvector in Docker and stores its persistent data under the configured `DATA_ROOT`; recordings are stored in the host-mounted, Git-ignored `runtime/private-audio` folder. The database service is only exposed on the private Compose network. PostgreSQL databases must have a dedicated name starting with `student_defense`; paths into the original `Code` directory are rejected by startup guards.

Use `.env.local.example` to prepare `.env.local` for local Compose. `start.cmd` builds and runs the local stack after the frontend and Whisper model setup above. Database and host audio/model files persist when containers stop; removing the database data directory deletes the PostgreSQL data.

Raw audio is **not stored in database rows**. `PrivateLocalStore` implements the storage adapter protocol with generated keys under `runtime/private-audio`; there is no public static mount. Only authorized owners and course faculty can stream recordings. Browser cookies authorize protected audio requests. Audio reads, transcript reads, consent, evaluation, flags and deletion create access events. Restrict the runtime directory using your OS account/NTFS permissions; the app uses restrictive POSIX modes where supported. This is not a substitute for institutionally reviewed encrypted storage, key management and production identity.

Limits: decoded audio 0.1 to 300 seconds, 20 MB per answer; file headers and decoding are checked. Supported browser containers include WebM/Opus, Ogg, MP4 and WAV. Audio is not automatically expired; authorized users can delete a recording through the API. Broader transcript/database retention and deletion must be set by institutional policy before pilot use. Audio files are not publicly accessible; backups must follow the same restrictions.

## Boundaries and next checks

Run **one backend worker**: mutation and model locks serialize processing. Background job queues, multi-worker locking and load testing are later work. Audio-processing requests are synchronous but saved state survives interrupted requests/server restarts. Login/notice is synthetic; production SSO, approved consent language, encrypted object storage and research de-identification are pending. Completion requires six processed answers; unsupported question generation pauses for faculty review. There is no timer job that records or submits speech automatically.

The browser has no typed-answer controls and the standalone backend removes the old written-answer, role-switch login, reflection-writing and manual-finish endpoints. Review flags are text metadata, not editable transcripts. Faculty retain grading authority.

\n
