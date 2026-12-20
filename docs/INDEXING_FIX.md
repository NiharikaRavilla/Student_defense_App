# Technical PDF indexing repair — December 3, 2026

## Follow-up: confirmed SQLite self-lock

The terminal traceback from the recurring failure identified `sqlite3.OperationalError: database is locked`, inside `chunks_for(project_id)` during upload. This was a separate failure from the short-span embedding defect below. After inserting the PDF, ingestion opened another session to read existing evidence while the first session still held its write transaction. Large writes can spill SQLite's page cache and block that separate reader under rollback journaling.

Ingestion now reads existing evidence through its own transaction before adding the new artifact. The profile combines that evidence with each new chunk exactly once. Artifact, chunks and profile still commit atomically. No timeout increase or database deletion is needed.

The indexing path was changed to avoid opening a separate reader while a large upload holds a write transaction. Uploads preserve the original report and store each extracted chunk once. This note records the historical indexing repair; its former automated test and verification script have been removed from this branch.

Restart the server using Ctrl+C followed by `start.cmd` in Student_Defense_App to load the fix, then retry the report upload.

## Earlier short-span embedding repair

The failed-upload event contained only a generic `indexing_failed` code. The configured LLM provider is `test`, so no OpenAI provider credentials are required for this upload. The exact failed bytes were rolled back and are not retained by the existing upload contract.

A concrete failure was reproduced with a PDF containing a normal methods paragraph and a standalone page number `1`. The paragraph-aware extractor correctly returns each source block separately. The deterministic embedding tokenizer previously ignored single characters and symbols, producing an all-zero vector for the page number. `validate_embedding` correctly rejected it, causing the entire transaction to roll back. The same problem was confirmed in previously stored technical PDF blocks containing short equation fragments and single-letter variables. This is a local test-adapter defect, not proof of an API-key configuration error.

The test embedding now uses a deterministic nonzero fallback for nonempty spans whose token hash vector would otherwise be zero. Existing nonzero vectors are unchanged. Real-provider dimensionality, finiteness and nonzero checks remain strict; fabricated fallback vectors are never substituted for OpenAI embeddings. Invisible non-whitespace control characters are omitted from analysis text with raw source text still preserved separately.

Short mathematical/source blocks stay stored and attributable. The coherent-sentence and question-quality gates still prevent page numbers or broken equations from becoming student questions. No existing artifact, recording, transcript, user or interview was deleted, and the original Code folder was not modified.

Verification: **47 backend tests pass**, including upload/atomic persistence of a synthetic PDF with a page number and equation, strict rejection of true zero vectors, control-character normalization and grounded questioning after upload. Original 169-file fingerprints match. Existing technical PDFs were also rechecked locally without changing their stored records. No paid calls were made.

To load this backend fix: stop the existing Student_Defense_App server with Ctrl+C, then run `start.cmd` again from that directory. A browser refresh alone does not reload Python modules. Hard-refresh http://127.0.0.1:8010 and select the failed report again. Its previous failed attempt left no partial artifact, so it can be uploaded again normally.
