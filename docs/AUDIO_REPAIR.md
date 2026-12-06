# Recording playback and silent-transcription repair

Latest follow-up: the Stop Recording button's generic `button:hover` style was overriding its red background while retaining white text. Scoped danger-button rules now preserve a dark red background and white text in normal, hover, active and focus states. The latest failed recording differs from the earlier silent file: it is a valid **1.62-second** WebM with nonzero signal (peak ~0.206, RMS ~0.058). VAD found no speech; an unfiltered local decode was also low confidence (no-speech probability ~0.639). The app now distinguishes this as `no_clear_speech_audio_retained`. Brief clips get one local no-VAD retry, accepted only when every returned segment passes speech-confidence/log-probability/compression checks. Uncertain segments are not selectively dropped into a misleading partial answer. The original remains retained and the student can retake with a complete audible response. This is not a claim that the 1.62-second recording was recovered.

Follow-up diagnostics: the app's speaker control is now explicitly **Mute question**, because it never controls the microphone. **Start microphone check** measures the selected input without making a recording or upload. It distinguishes a running-but-silent input from a suspended/unavailable Web Audio meter and offers **Enable input meter** when the browser pauses it. Normal pauses after a detected signal are not reported as a failed microphone. Audio processing is off by default while troubleshooting; background-noise reduction is opt-in. These changes improve diagnosis, but do not establish whether the physical Windows input is working: run Windows Settings → System → Sound → Input → microphone test first, then choose that same input in Chrome/Edge and in the app. No Windows settings or microphone hardware were modified, and no microphone was activated by the agent.

The reported 71.5-second recording was inspected locally without uploading it or printing a transcript. The original WebM/Opus file is valid and decodes to 1,143,360 samples at 16 kHz (71.46 seconds), but **every sample is zero**: peak 0, RMS 0, nonzero sample count 0. Whisper returned no speech. The generic `transcription_failed_audio_retained` message obscured this distinction. Nothing can recover spoken words from digital silence; the original recording remains retained rather than being replaced with invented text.

The browser-created WebM also has no finite container or stream duration metadata. The application previously depended solely on native playback of that blob and served saved media as a streaming response without a finite content length or byte-range support. These are separate playback/seekability shortcomings; the absence of audible sound in this particular file is explained by its silent samples.

## Changes

- Select an input microphone and see its label and live input meter while recording. Enumeration does not activate the microphone; capture still starts only on explicit Start Recording.
- The same captured stream feeds the input meter and MediaRecorder. Meter audio is not connected to speaker output. TTS and preview playback stop before capture begins.
- A draft is decoded locally after Stop. A finite 16-kHz mono PCM WAV is produced **for preview**; an explicit Play button, native controls and download link allow review. The original MediaRecorder blob is still what is uploaded and stored.
- Digital-silence drafts show an actionable warning and disable Submit. Very quiet audio gets a warning rather than being silently normalized into an answer. Browser preview decode failures retain a native fallback and a clear error.
- Saved playback uses an authorized WAV representation with a finite length and HTTP byte-range responses for seeking. Original bytes remain available only to authorized users through `?format=original`. No private file paths are publicly mounted.
- Local Whisper checks the decoded signal and raises a distinct silence error. Silence never reaches the evaluator as an invented transcript. Failure messages explain the needed microphone check.
- A submitted turn with **failed transcription and no transcript** can be explicitly retaken. The old storage key, digest, timestamps and failure/model metadata remain in a private attempt history. A transcript-bearing/evaluated answer cannot be silently replaced. Retake submissions are idempotent; earlier attempt bytes remain authorized at `?attempt=1&format=original` (1-based prior attempts; 0 is current).
- Explicit deletion and the retention job delete all audio attempts associated with an expired/deleted turn, not just the newest file.

No authentication, ASU-ID registration, question-quality gating or transcript-evaluation semantics were removed. No external or paid inference was used for the repair. The original `../Code` application is untouched.

## Resume the failed answer

1. Restart **Student_Defense_App** with `start.cmd`, then open http://127.0.0.1:8010 and hard-refresh.
2. Sign in using your existing local ASU-ID account and reopen the same defense. The failed audio remains saved; you do not need to upload the report again or create another account.
3. Select the intended **Microphone**. If needed, check the system microphone mute switch and browser/OS microphone input permissions.
4. Select **Retake failed answer**, then **Start Recording**. Speak a few words and confirm that the input meter moves. If it stays at zero, stop and choose/check another input before recording a full answer.
5. Stop. Select **Play my recording** and confirm you can hear your voice. If the draft is silent, Submit stays disabled; retake it.
6. Submit the audible recording. The app preserves the first failed attempt, transcribes the retake locally, and continues the existing interview.

The software can detect and explain a silent capture; selecting/unmuting a real microphone requires a hands-on check on the student's machine. No physical microphone or browser speaker test was possible through the available tools. Automated checks cover device selection, silence prevention, playback controls, seekable saved WAVs, retained original bytes, safe retakes and retry idempotency.
