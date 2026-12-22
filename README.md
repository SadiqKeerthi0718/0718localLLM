# ATLAS — Local AI Assistant

Formerly AEG-RAG. ATLAS combines general chat, code drafting, and document answers with source evidence.

## Adaptive reasoning, fact checks, Advanced RAG and evaluation

Choose **Adaptive reasoning** in General chat to select effort based on the request. Short requests can use a direct answer; incomplete requests with no prior subject can ask for clarification. Complex questions receive bounded step-by-step guidance and a review. ATLAS Auto may generate an independent second answer when resources permit, and can request a further review if the answers differ. Manual selection uses the selected model. Exact agreement does not establish truth. The response details show the effort, alternative answer when produced, and any recent synthetic benchmark score without presenting that score as answer confidence.

Every queued response can display deterministic **Fact checks** for explicit arithmetic, invalid ISO calendar dates, unknown source IDs and numbers absent verbatim from cited excerpts. Formatting, rounding and derived quantities can produce advisory warnings; inspect the evidence. Existing document claim verification remains the semantic check. General chat without evidence cannot be verified by these checks alone.

Use **Research · PDFs** or select **Advanced · multi-query and page context** in retrieval settings. This mode performs bounded query decomposition, merges ranked candidates, optionally reranks the fused candidates when local resources permit, and includes relevant same-page or adjacent-page context with original page attribution. The page groups are derived from already indexed passages; older PDFs do not require re-indexing. New imports prefer nearby sentence or paragraph boundaries within the existing token budget. Tables and visual descriptions extracted by the existing ingestion system remain page-attributed. Retrieval performance shows query count, source pages and added context.

Open **Memory · Diagnostics → Evaluation** or search Model evaluation in the command palette. Choose up to three installed models, including an enabled Personal adapter, and run the quick six-case or full eighteen-case synthetic suite. It directly measures raw model answers, bypassing calculator and dictionary shortcuts. The six categories include math, logic, English, coding output, supplied-passage grounding, and abstention. Exact-match scores ignore case and terminal punctuation; a separate narrowly normalized content score accepts citation spacing or explicit UNKNOWN formatting differences. Reports include per-question results, generation rates, elapsed time and available system memory. These are small synthetic diagnostics, not estimates of overall intelligence or real document retrieval accuracy. Reports are saved locally and included in workspace backups. Stop cancels the current generation and preserves completed cases as an incomplete report. Run `python -m scripts.check_intelligence --port 8779 --pdf` against a disposable workspace for a live benchmark and two-page retrieval check.

## Privacy, workspace and recovery

Open **Privacy & recovery** to enable the optional encrypted browser conversation vault. A passphrase of at least 12 characters derives an AES-256-GCM key with PBKDF2-SHA256 (600,000 iterations, random salt). Each record uses a fresh random nonce and authenticated context. Enabling migrates saved chat records, drafts, pending queue metadata, project instructions and memory notes into encrypted storage, after queued work finishes. New queued image payloads are encrypted while pending. The passphrase and decrypted key are not persisted. Lock manually or choose an idle timeout; the app locks again when reloaded. Only one browser window in a profile can unlock the vault at a time. Keep the passphrase safe: there is no password recovery. The vault is a browser-workspace protection feature, not an operating-system access control boundary. Indexed PDFs, server-saved artifacts, schedules and reviewed training data remain separate local workspace files. Explicit chat exports can still be plaintext.

When unlocked, ATLAS saves an encrypted vault backup locally after enablement and daily when available, retaining three per vault. Download a backup or restore one into an empty browser profile using the original passphrase. Restoration verifies encrypted records and does not replay pending jobs. The local server stores only encrypted vault envelopes. Saved conversations can be deleted through the chat UI; older backup snapshots may retain their prior contents until retention removes them.

Privacy also includes persisted tool permission switches for web research, computer actions, native app handoffs, isolated code execution, training/downloads and microphone transcription. These restrict future actions through the local server. ATLAS detects common instruction-like patterns in public webpage and retrieved PDF text. Suspect web excerpts are excluded from synthesis, and PDF replies show a warning. These checks are advisory and cannot detect every prompt injection. Existing code sandboxing remains in place.

The workspace bar supports session tabs, drag-and-drop tab ordering, sidebar chat drops, read-only split conversation view, and response previews. Use **Preview** on a reply to view formatted content or its source, copy it, save it or open it in Code Studio. HTML artifacts are reconstructed from an allowlist in a sandboxed frame without scripts or network access; the existing Code Studio provides separately isolated execution on user request. Preferences lets you choose distinct Command/Ctrl + Shift + number shortcuts for new tab, split and preview. Keyboard focus, tab navigation, responsive panels and reduced motion are supported.

The local service creates verified, private-directory workspace snapshots daily while idle and retains the three latest. Each snapshot includes SQLite backups, indexed PDFs, tool settings and reviewed training data/adapter files when available. Large model bases and dictionaries are excluded; reinstall missing bases when restoring. Workspace snapshots are local files, separate from the encrypted browser vault. The Privacy & recovery panel lists integrity checks, snapshot verification and local encrypted vault backups. For disaster recovery, run `python -m scripts.restore_workspace /path/to/snapshot /path/to/new-workspace` to verify checksums and restore into a new directory without overwriting existing files. The desktop reads its workspace location from `~/Library/Application Support/ATLAS/workspace.txt`.

The native launcher retries unexpected backend termination up to three times in five minutes, preserves the loaded workspace when it reconnects, and monitors service responsiveness. It bounds WebKit reload attempts and rotates the local service log on launch. For safe local app updates run `bash macos/update.sh` (build and install), `bash macos/update.sh --built` (install an existing verified build), or `bash macos/update.sh --rollback` (restore the most recent previous bundle). The updater verifies the bundle, waits for the running app to quit, preserves the previous bundle and checks startup before reporting success. It does not change the workspace data. Downgrades to pre-vault builds use a storage-compatibility shim and are refused when tool restrictions would be lost; older builds cannot unlock an encrypted vault. Reinstall a vault-capable build to access that data. Use `python -m scripts.check_privacy_workspace` for browser vault and workspace checks, and `python -m scripts.check_stability --seconds 60` for a bounded repeat-job and memory smoke test. The `--mutate-policy` privacy test option is for a disposable workspace only.

## Live web, computer assistant and training profiles

Choose **Web research · online** in the response mode or the task selector. Ask a fresh research question or paste a public HTTP(S) URL. ATLAS sends only the entered query to a public search provider, using Google News RSS for headline-oriented queries, a relevance-filtered Bing RSS search, and a Wikipedia fallback. It reads bounded excerpts from up to three distinct public domains where available; news headline feeds may provide snippets rather than full articles. Local Ollama synthesis uses numbered citations and displays the linked sources, retrieval time, publication dates when reported, and warnings for missing or weak citation coverage. Domain labels identify government and academic domains where applicable; they do not certify the accuracy of a page. Read original sources for consequential or current claims. No search result is executed as code. Private addresses, unusual ports and redirects to local networks are blocked. Preferences → Offline-only disables public web research, including queued web requests when dispatched. General chat remains local.

Open **Computer assistant** in the sidebar. Enter a specific folder path and filename query to search at most 5,000 non-hidden entries without reading file contents. Select a result, enter a relative destination folder and preview its move. Approve only the displayed source and destination. Moves refuse symlinks, stale previews, files changed after review and existing destinations; they operate on one regular file within the same filesystem. Create persistent local scheduled reminders, optionally with an allowlisted app handoff. Overdue items appear when ATLAS is running and can be dismissed or opened manually. Dictate or type “Remind me in five minutes to review notes” or “Open Calendar” to prepare an approval card. Calendar and Reminders creation uses fixed AppleScripts with user-entered titles, collection names and times passed as arguments. Native creation requires macOS Automation permission and approval in the panel; ATLAS does not read existing calendars, reminders or app contents.

Learning now offers model-specific MLX profiles for Qwen 4B CV, Qwen 4B and Qwen 8B. The existing 4B CV base is bundled. The other profiles require additional pinned model downloads from Hugging Face, available through the Learning panel on explicit request. The downloads and adapters remain in the workspace outside the Mac app. Adjust bounded LoRA rank, layers, steps and learning rate; training reports elapsed time, progress, step loss, validation loss and exact-match baseline/candidate checks. Reviewed datasets can be imported and exported as JSON or JSONL, with an explicit review confirmation, atomic validation, duplicate rejection and a near-duplicate guard between train and test splits. Passing adapters are retained with their profile, dataset fingerprint, configuration and evaluation report. Explicit activation or rollback selects a saved passing adapter without modifying Ollama weights. Retired versions can be deleted; removing an approved example invalidates the derived versions. Training and inference are kept separate to reduce memory pressure. No candidate is enabled automatically merely because a training run completes.

Run `python -m scripts.check_web_computer_learning` with Playwright and Chrome to exercise the installed app without changing real training data. Use `--mutate-learning` only with a disposable development workspace. Run `python -m scripts.check_learning` for a temporary local training, evaluation and adapter-reload smoke test.

## Advanced reasoning, memory and agents

**Math** in More tools → Research settings runs offline without an Ollama model. General chat also recognizes explicit symbolic commands such as `solve x^2 = 4`, `differentiate x^3`, `integrate sin(x)`, `factor x^2 - 1`, and `expand (x+1)^2`. The restricted SymPy worker accepts variables x, y and z, explicit multiplication, selected elementary functions, and bounded integer powers. Equation solving supports one-variable polynomial equations through degree four. It validates returned roots and checks closed-form integrals by differentiation. The worker has a ten-second timeout and never evaluates arbitrary Python. Unsupported expressions are reported rather than guessed. Complex word problems can use the Mathematics Agent's advisory reasoning.

Choose **Agents · Advanced reasoning** in General chat and select Auto or a specialist. The coordinator selects Mathematics, Coding, Document Analysis, Research, Planning or Verification based on the request. Mathematics uses an available exact local calculation first. Document and Research agents can use selected PDFs with the existing retrieval and claim verification workflow. Research without PDFs can plan local research and assess supplied information; live web search is unavailable. Other specialists use the current local model with a bounded Thinking review. Coding checks fenced Python syntax without executing it. The response includes the actual coordinator, specialist and verification stages. Model reviews are advisory; these workflows never autonomously run code, modify files or send prompts to external inference services. Existing document retrieval dependencies may fetch model metadata or weights if needed.

Open **Memory · Diagnostics → Memory** to manage saved notes. Enable saved notes and optionally use a separate memory scope for each workspace project. Choose a scope, edit notes and save. New notes can expire after 7, 30 or 90 days, or never; each note can have its own expiry. Expired notes are removed when their scope is accessed. Existing notes remain valid unless you change their expiration. Automatic conversation summaries show recent user requests and short, unverified reply excerpts. Optional cross-chat recall includes relevant excerpts from recent chats within the same scope and never includes temporary chats or imported code context. Search saved conversations in the Memory panel for topic matches. The search uses a cached local BGE encoder when available, with keyword fallback, and keeps only match indexes on the local server. Search is limited to recent excerpts rather than all historical messages. Notes and conversations remain in the current browser profile. Erasing notes leaves chat history intact; disable cross-chat recall or delete conversations to stop using those excerpts.

With Playwright, Chrome, and local Ollama models installed, run `python -m scripts.check_reasoning_memory_agents` for symbolic calculations, project isolation, note expiration, summaries, memory search and a live specialist workflow.

## Adaptive runtime and reliability

ATLAS Auto uses the question type, available resources, measured generation rates and whether a compact model is already resident in Ollama. It can prefer another suitable compact model after repeated local failures or enough helpfulness feedback. Manual model selection never automatically changes. Auto chat can try remaining installed Qwen candidates after a failed generation. With limited resources, the fallback stays within compact models. These runtime observations are bounded, contain no prompts or replies, and reset when the local service restarts. Helpful and Unhelpful still persist with chat history.

Thinking reviews a draft once. In Auto it can use a different installed Qwen model when resources permit; on manual selection or resource pressure it uses the selected model. A truncated answer or unfinished code fence triggers one bounded repair attempt, even in Instant. ATLAS keeps the draft and displays a review warning if the repair fails. Response details distinguish completion and format warnings, available PDF claim results, and advisory model review. They do not estimate factual accuracy or guarantee correctness.

The browser and server honor High, Normal and Background priority for queued requests without interrupting active generation. Older background requests are eligible for priority aging. The existing chat ordering, independent dictionary/indexing lanes and Stop control remain. General chat uses a compact context excerpt when a previous reply is too long, and Instant disables Qwen's internal thinking to reduce latency. Auto prefers a warm compact model where appropriate, enabling Ollama's own prompt-prefix reuse; power-saving requests keep models resident only briefly. Responses are not cached. A streaming call has a five-minute deadline, and General chat uses a two-minute socket timeout.

Open Memory · Diagnostics and choose Diagnostics for live queue wait, first visible text, duration, generation speed, prompt tokens, load time, prefill time, and locally observed model feedback and failures. Ollama's running-model report shows resident model size and accelerator allocation when available. Those values are separate from process RSS and are not a full GPU memory profile. Run `python -m scripts.check_runtime` with Playwright, Chrome and installed Ollama models for a live smoke test of Auto, feedback, diagnostics and Thinking.

## Workspace and navigation

The sidebar groups Projects, Saved replies, Documents and Code Studio, with less frequent actions under More tools. Open the command palette with ⌘K or Ctrl+K to search commands and conversation titles. Arrow keys move through results and Enter opens one. The Mac Code Studio shortcut is now ⌘⇧K.

Projects group chats and store up to 1,200 characters of General chat instructions. Create one from Projects and edit its instructions by clicking the project name in the header. Instructions are captured when a request is queued. Drafts are separate for each project and conversation. Memory scopes continue to be controlled in the Memory panel. Projects and saved replies live in the current browser or desktop profile.

Use Save or Pin below a reply to find it later in Saved replies. More contains branching, feedback and teaching actions. Response details show the model, routing reason and review status when available. Preferences includes typeface, text size, accent and reduced motion. Dark, light and OLED themes remain available.

Select Read beside a PDF citation, or Read in Documents, to view pages beside chat. The reader offers page selection and zoom. On small screens it uses the lower portion of the window. Ask about PDF selects the whole document for retrieval, so answers are not restricted to the displayed page. Pages are rendered as images. Use the original PDF for text selection. Drop one PDF on the composer to upload it, or attach up to three supported images for Vision.

Run `python -m scripts.check_interface` with Playwright and Chrome for project drafts, saved and pinned replies, branch editing, command navigation, typography and PDF reading. The script uses temporary browser storage and the running local service.

## Voice assistant

Open **Voice assistant** below the composer. Tap the microphone for offline dictation, then review the draft before sending. **Start hands-free** opts into automatic sending in General chat. Say “Hey ATLAS, define serendipity” in one utterance. Change the wake phrase to two or more English words, for example “Hello Orbit”. Recognition uses local Whisper after a pause, so a wake phrase can be missed or misheard. Say the phrase followed by “stop listening” to end the session. Escape or Stop voice also turns off the microphone and cancels speech.

Choose an installed local English voice and preview it. Voice choice, speed, pitch, silence duration and wake phrase persist on this browser. Listening and automatic sending never start on launch. The optional follow-up setting accepts a question started within 12 seconds after a spoken answer without the wake phrase. Interrupt a spoken hands-free reply to ask a replacement question without the phrase. The optional audio interruption detector monitors loud sounds during speech. Use headphones to reduce false triggers. Leave it off for manual interruption.

In the Mac app use **⌘J** to toggle the floating mini assistant, and **⌥⌘V** to dictate, finish or interrupt. The workspace also accepts Ctrl/⌘ + Shift + Space. Shortcuts are in-app. The floating window can stay visible over other apps. Hiding, minimizing or closing the voice controls stops listening. The full-screen app and browser use an in-page panel. Speech synthesis depends on installed voices and WebKit support. Voice requests and answers are saved as regular chats. Local Whisper uses temporary audio files. No cloud speech service is configured.

With Playwright and Chrome installed, run `python -m scripts.check_voice_assistant` to exercise the controls using simulated microphone and speech APIs.

## ATLAS Vision

Use **＋ Image** in General chat, paste a screenshot into the question box or drop images onto the composer. Attach up to three PNG, JPEG or WebP files, each up to 12 MB and 40 megapixels. The browser flattens transparency onto white and converts each image to JPEG up to 2,048 pixels on the long side. Crop small labels for best results.

**Extract text** uses macOS Vision alone, including when Ollama is offline. The Mac app bundles its OCR helper. Development checkouts need Swift command-line tools. Other modes combine OCR with local Ollama `moondream:latest` observations and a selected Qwen model. The text model receives extracted evidence, not pixels. Auto, manual Ollama models and image-specific prompts are supported. Personal adapters and PDF retrieval are separate workflows. Compare needs two or three images. Use Handwriting, Chart or diagram, Debug screenshot or Solve math for targeted questions. Check labels, formulas, handwriting and small code against the original before relying on them.

The browser holds resized images in IndexedDB while queued, including paused retries, and requests removal on completion or cancellation. The OCR helper uses a temporary file. Chat history retains the question, answer, descriptions and extracted text. Reattach the original to ask another visual question. The image workflow requires loopback Ollama for visual analysis. No new training is involved.

Run `python -m scripts.check_vision --live` with Playwright and Chrome to exercise OCR, queue cleanup, responsive layout and two-chart comparison on the running app.

## Response controls

In General chat, choose **Instant** for a single reply or **Thinking** for a draft and a second pass with the same Ollama model. A second pass can still be wrong. ATLAS labels skipped or failed reviews. Calculator and dictionary shortcuts bypass model review. **Research** requires selected PDFs, combines adaptive and hybrid retrieval, and requests evidence checks. It saves document answers as workspace outputs.

**ATLAS Auto** considers task cues, RAM, battery and available macOS CPU throttling signals. For quick conversation, it can compare median generation rates after three samples of at least 24 generated tokens per 4B model in this server session. Throughput measures speed only. Auto chat can try one other installed Qwen model on failure. Manual model selections stay fixed.

Choose **Memory** to save notes. Scopes are browser-wide, so select the intended project before sending. Notes are off by default. Save edits or removals before changing scopes. Each scope holds up to 12,000 characters. Short banks are included in full. For longer banks, prefix important lines with an asterisk. ATLAS sends the bank to the local service for single-model Ollama chat and uses a cached BGE encoder when available, with keyword fallback. At most 1,600 characters of notes enter the prompt. Erasing notes leaves existing chat history intact.

**Temporary chat** uses a separate conversation without saved notes, drafts, persistent queue or browser history. Close the dialog to clear it. The server processes replies in memory and the browser requests removal after each response. This does not guarantee secure erasure or control external logging.

**High priority** moves a new request ahead of lower-priority pending work in other chats. It preserves earlier turns in its chat and does not interrupt active inference. Regular PDF indexing has a separate worker. Corpus operations share a lock and vision uploads use the inference queue. Open **Diagnostics** to see CPU, RAM, resource policy and recent timing samples.


## Research architecture

Resource-Aware Adaptive Retrieval-Augmented Generation with Claim-Level Evidence Verification on Apple Silicon

## Local application

The repository now includes a loopback-only, single-user document workspace.
It serves the frontend and backend together; Node.js and Streamlit are not required.

### Start on macOS

Double-click **Launch.command**, or run from the project root:

```bash
.venv/bin/python -m src.application.server --port 8765
```

Open http://127.0.0.1:8765. Keep the terminal running.
Start Ollama separately with `ollama serve` if using the Python command.
The launcher starts Ollama when the CLI is installed and the daemon is offline.

Upload a PDF (maximum 20 MB / 3,000 extracted chunks), select its checkbox,
choose a locally installed model, and ask a question. Sources expose page numbers,
extracted passages, and links to the original PDF. Optional NLI checks display
individual claim verdicts; no overall correctness guarantee is implied.
The interface supports removing documents, downloading an answer as plain text,
and choosing hybrid or adaptive retrieval. Conversation messages last for the
current page session; document storage persists in `.aeg_workspace/`.

### Models and resource behavior

`qwen3:4b` on the development Mac resolves to Thinking-2507, not the original
hybrid-thinking Qwen3 release. An API `think: false` request does not establish that
reasoning is disabled. The local app uses an explicit 3,072-token generation budget,
8,192-token context, and 180-second request timeout so this model has room to finish.
These application settings do not alter historical benchmark settings.
The interface shows the actual selected model; generation may take a few minutes.

Application version 0.2.0 adds guarded sentence localization for literal Q&A answers,
finite change/change(s) predicate recognition, and source-bounded citation-group
normalization. Original answer text is retained in API raw_answer; invalid citation
references are flagged, not silently repaired. The localization profile remains
opt-in outside the app, and NLI thresholds are unchanged.

For an explicitly non-thinking candidate, install separately:

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

This downloads approximately 2.5 GB. Refresh the model list after installation.
Auto prefers that tag for quick conversations when installed. The `AEG_MODEL` environment variable
selects the backend default, and `AEG_OLLAMA_URL` changes the local Ollama endpoint.

The embedding, reranking, and NLI weights must be cached or downloadable on first use.
On new uploads, macOS Vision attempts OCR for image pages with fewer than five text characters. Swift command line tools are required for OCR. Review extracted passages for errors. The application queues at most four tasks and
runs language model generations sequentially to limit memory contention. Adaptive mode can now load and reuse the reranker when budgets allow. The research router retains the
existing no-cold-start reranker policy; it may skip reranking.

### Verification and known limits

HTTP-handler, queue, persistence, invalid-upload, and pipeline-contract tests live
in `tests/test_application.py`. They exercise HTTP parsing in memory without
opening a listener. They do not replace a real browser-to-server check.
A real PDF was parsed, embedded, and persisted during development.
The Mac-launched application has now passed live browser checks for PDF upload,
duplicate detection, grounded answers, abstention, source-PDF links, and answer
download, with no browser console errors observed. Shell access to live loopback
services remains restricted. See VALIDATION.md for measured timings and observed
NLI, extraction, and citation-format limitations.

This is a local research application, not a multi-user Internet deployment.
It binds to 127.0.0.1, checks Host/Origin, limits request sizes, escapes displayed
content with DOM text nodes, and stores documents under content-hash identifiers.
Claim verdicts, citations, and lexical metrics remain fallible model/proxy outputs.



[![Python 3.11](https://img.shields.io/badge/python-3.11.18-blue.svg)](https://www.python.org/downloads/release/python-31118/)
[![Platform](https://img.shields.io/badge/platform-Apple%20Silicon%20M4-black.svg)]()
[![Hardware](https://img.shields.io/badge/memory-16GB%20Unified%20RAM-green.svg)]()
[![Tests](https://img.shields.io/badge/tests-574%20passed-brightgreen.svg)]()
[![LLM](https://img.shields.io/badge/LLM-Qwen3--4B%20(Ollama%20Metal)-orange.svg)]()
[![NLI](https://img.shields.io/badge/NLI-DistilRoBERTa--base%20(MPS)-purple.svg)]()

**ATLAS** is a resource-aware, evidence-verifying document question-answering architecture optimized for Apple Silicon (MacBook Air M4 / 16 GB unified memory). It dynamically balances retrieval complexity against system memory pressure, extracts generated claims into atomic propositions, and verifies them against retrieved multi-chunk evidence using local neural Natural Language Inference (NLI).

---

## 🎯 Key Innovations & Architecture

```
User Query
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ 1. Adaptive Retrieval Router                                │
│    - Feature Analysis: Query length, lexical density        │
│    - Telemetry Check: System available RAM & process RSS   │
│    - Routing Policies:                                      │
│      ├── Dense Semantic Search (FAISS + BGE-small-en-v1.5)  │
│      ├── Sparse Lexical Search (Rank-BM25)                  │
│      └── Hybrid Search (Dense + BM25 RRF, k=60)             │
│          └── Conditional Reranking (MiniLM-L6 CrossEncoder) │
└──────────────────────────────┬──────────────────────────────┘
                               │ Top-K Candidates (K=5)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ 2. Grounded Answer Generation                               │
│    - Local LLM: Qwen/Qwen3-4B via Ollama Apple Metal daemon │
│    - Grounded Prompt Template with Strict Citation Linking  │
│    - Calibrated Abstention Directives for Insufficient Info │
└──────────────────────────────┬──────────────────────────────┘
                               │ Generated Answer + Sources ([S1], [S2]...)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ 3. Claim-Level Evidence Verification Pipeline               │
│    - Atomic Claim Extractor (sentence & sub-claim parser)   │
│    - Evidence Aligner (Citation-mapped & Multi-Entry Bundler)│
│    - NLI Inference Engine (cross-encoder/nli-distilroberta) │
│      Verdicts: SUPPORTED | CONTRADICTED | NOT_ENOUGH_INFO   │
│    - Verification Coverage & Latency Profiling              │
└──────────────────────────────┬──────────────────────────────┘
                               │
                               ▼
            Verified Output + Claim Evidence Audit
```

1. **Resource-Aware Adaptive Routing:** Avoids costly cross-encoder reranking on simple lookup queries while dynamically dispatching multi-hop queries to hybrid retrieval and cross-attention reranking.
2. **Grounded Local Generation:** Employs quantized `Qwen3-4B` through the local Ollama Metal backend to enforce citation grounding (`[S1]`, `[S2]`) without cloud API dependency.
3. **Claim-Level Evidence Alignment & Bundling:** Resolves cited and uncited claims, bundles complementary adjacent chunks to synthesize multi-passage evidence, and applies explicit evidence token limits. Generation truncation is reported separately.
4. **Neural Entailment Verification:** Evaluates premise-hypothesis textual entailment on Apple Silicon Metal Performance Shaders (`mps`), producing fine-grained claim verdicts (`SUPPORTED`, `CONTRADICTED`, `NOT_ENOUGH_INFO`, `UNVERIFIABLE`).
5. **Apple Silicon Hardware Optimization:** Enforces strict memory budgets, unified memory RSS tracking via `psutil`, device-synchronized stage timing (`torch.mps.synchronize()`), and automatic accelerator cache reclamation (`torch.mps.empty_cache()`).

---

## 🔬 Seven Experimental Configurations (Phase 7B.6B)

The evaluation runner compares the system across seven reproducible configurations:

| ID | Configuration Name | Retrieval Policy | Reranker (CrossEncoder) | Verification (NLI) | Evidence Bundling |
| :---: | :--- | :--- | :---: | :---: | :---: |
| **C1** | `dense_baseline` | Dense FAISS (BGE-small) | Disabled | Disabled | N/A |
| **C2** | `hybrid_rag` | Dense + BM25 (RRF fusion) | Disabled | Disabled | N/A |
| **C3** | `full_aeg_rag` | Adaptive Routing | Conditional ($K_{\text{cand}}=10 \rightarrow 5$) | Enabled (`mps`) | Multi-Entry |
| **C4** | `ablation_no_routing` | Fixed Hybrid | Unconditional ($K_{\text{cand}}=10 \rightarrow 5$) | Enabled (`mps`) | Multi-Entry |
| **C5** | `ablation_no_reranking`| Adaptive Routing | Disabled | Enabled (`mps`) | Multi-Entry |
| **C6** | `ablation_no_nli` | Adaptive Routing | Conditional ($K_{\text{cand}}=10 \rightarrow 5$) | Align Only (NLI $0\,\text{ms}$) | Multi-Entry |
| **C7** | `ablation_no_evidence_bundling` | Adaptive Routing | Conditional ($K_{\text{cand}}=10 \rightarrow 5$) | Enabled (`mps`) | Single-Entry |

---

## 📂 Multi-Domain Evaluation Benchmark

The benchmark dataset (`data/evaluation/phase7b6_dataset_v2.json`, SHA-256: `1b725051038723289c4fa96eb6432553133a1c1b9a29623886e8b7ba055250e9`) consists of **49 manually curated, source-grounded questions** and **84 factual atoms** across three academic corpora:

- **Blockchain Systems (`bct2marks.pdf`):** 24 questions, 33 factual atoms.
- **English Fluency & Pedagogy (`keerthiEnglishclass.pdf`):** 10 questions, 25 factual atoms.
- **Large Language Models (`llm book.pdf`):** 15 questions, 26 factual atoms (299 pages, 531 chunks).

### Answerability Taxonomy
- `answerable`: 34 questions
- `partially_answerable`: 5 questions
- `unsupported_by_document`: 5 questions
- `temporal_unanswerable`: 2 questions
- `out_of_scope_unanswerable`: 3 questions
- `conflicting_evidence`: 0 questions

---

## 🏗️ Repository Layout

```
.
├── configs/                     # System configuration YAML files
│   ├── generation_config.yaml   # LLM parameters, temperature, token limits
│   ├── router_config.yaml       # Query feature thresholds & routing policies
│   └── verification_config.yaml # Entailment thresholds & NLI configuration
├── data/
│   ├── raw_documents/           # Ground truth corpus PDFs (bct2marks, keerthi, llm book)
│   ├── indices/                 # Serialized FAISS indices & BM25 docstores
│   └── evaluation/              # Frozen ground truth datasets & document inventories
│       ├── phase7b6_dataset_v2.json  # Frozen 49-question benchmark dataset
│       └── phase7b6b/           # Benchmark execution outputs & synthesis reports
├── src/
│   ├── ingestion/               # Document loading, chunking & normalization
│   │   ├── pdf_loader.py        # PyMuPDF-based document parser with page mapping
│   │   ├── chunker.py           # Overlapping token-bounded chunker with SHA-256 IDs
│   │   └── text_cleaner.py      # Unicode normalization & whitespace filtering
│   ├── retrieval/               # Dual dense-sparse retrieval & cross-attention reranking
│   │   ├── embeddings.py        # BAAI/bge-small-en-v1.5 MPS embedder
│   │   ├── vector_store.py      # FAISS IndexFlatIP dense store
│   │   ├── bm25_store.py        # Rank-BM25 sparse store
│   │   ├── hybrid_retriever.py  # Reciprocal Rank Fusion retriever (RRF k=60)
│   │   ├── reranker.py          # Cross-encoder (ms-marco-MiniLM-L-6-v2) on MPS
│   │   └── router.py            # Latency/resource-aware adaptive query router
│   ├── generation/              # Local LLM generation & citation grounding
│   │   ├── llm_client.py        # Robust Ollama HTTP client with Metal keep-alive
│   │   ├── prompt_builder.py    # Strict citation-linking prompt builder
│   │   └── generator.py         # Grounded generator with latency/token tracking
│   ├── verification/            # Claim extraction & NLI evidence verification
│   │   ├── claim_extractor.py   # Atomic claim tokenizer & citation mapper
│   │   ├── evidence_aligner.py  # Single & multi-entry complementary evidence bundler
│   │   ├── nli_verifier.py      # Cross-encoder NLI engine (DistilRoBERTa on MPS)
│   │   └── pipeline.py          # End-to-end verification coordinator
│   └── evaluation/              # Reproducible benchmark runner & metric calculators
│       ├── configurations.py    # 7-configuration registry & ablation definitions
│       ├── metrics.py           # Micro, question-macro, and domain-macro aggregators
│       ├── runner.py            # Synchronized benchmark runner & artifact streamer
│       └── master_report.py     # 12-section cross-configuration synthesis reporter
├── tests/                       # Comprehensive unit and regression test suite (574 tests)
├── scripts/                     # Operational CLI entry points & validation tools
│   ├── run_phase7b6b_benchmark.py # Main benchmark execution CLI
│   └── patch_openmp.py          # Clean OpenMP duplicate library handling
├── requirements.txt             # Pinned project dependencies
└── README.md                    # Project documentation
```

---

## ⚡ Quickstart & Usage

### 1. Environment Setup

Prerequisites: macOS with Apple Silicon (M1/M2/M3/M4), Python 3.11, and [Ollama](https://ollama.ai/).

```bash
# Clone the repository
git clone https://github.com/fakecroaz0714/0718localLLM.git
cd 0718localLLM

# Create and activate Python 3.11 virtual environment
python3.11 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Launch Local LLM (Ollama)

Ensure Ollama is running and pull the `qwen3:4b` model:

```bash
ollama serve
# In another terminal:
ollama pull qwen3:4b
```

### 3. Run the Automated Test Suite

Run all 574 automated unit and regression tests:

```bash
pytest tests/
```

### 4. Execute Benchmark Runner

#### Synthetic Dry-Run (Smoke Test)
Execute an instant mock smoke test across all seven configurations without downloading weights:

```bash
python scripts/run_phase7b6b_benchmark.py --config all --dry-run --limit 2
```

#### Controlled Live Benchmark Execution
Execute the production benchmark across all 49 questions and 7 configurations:

```bash
python scripts/run_phase7b6b_benchmark.py --config all --run-id phase7b6b_real_20261121_001
```

Each completed configuration preserves:
- `report.md`: Markdown summary with metric tables.
- `metadata.json`: Hardware, platform, and model residency metadata.
- `results.jsonl`: Streaming raw per-question JSON records.
- `summary_metrics.json`: Aggregated micro, question-macro, and domain-macro statistics.
- `top_level_experiment_summary.json` & `report.md`: Consolidated cross-configuration report.

---

## 📊 Evaluation Metrics Semantics

- **Micro-Averages (Pooled):** Pools raw numerators and denominators across all evaluable observations prior to division (e.g., citation precision, recall, claim rates).
- **Question-Macro Averages:** Arithmetic mean across evaluable questions ($\frac{1}{N}\sum m_i$).
- **Domain-Macro Averages (Unweighted):** Computes pooled ratios within each domain, then computes the unweighted arithmetic mean across evaluable domains.
- **MRR@5:** Evaluated as a question-macro query-level mean ($\frac{1}{N}\sum \frac{1}{\text{rank}_i}$), not a pooled micro ratio.
- **Zero-Denominator Handling:** Returns `None` (excluded from macro means) rather than distorting arithmetic with `0.0`.

---

## 🛡️ License & Academic Integrity

Developed as part of a final-year research project on resource-efficient RAG architectures on Apple Silicon. Code released under the MIT License.

### Two-model workflows

After restarting the application, choose Single model, Automatic routing, Draft and
review, or Compare answers in Research settings. Select a primary 4B model and a
different installed 8B model as the advanced model. Install the latter on the Mac
with `ollama pull qwen3:8b` (about 5.2 GB), then refresh the model list. Model roles
are user-selected; the app validates installation and distinct names, not parameter counts.

Automatic routing uses an initial transparent heuristic: multiple selected documents,
more than 45 question words, or analysis/comparison keywords select the advanced model.
It has not been calibrated as a difficulty predictor. A missing advanced model causes
an actionable error when needed, rather than an undisclosed fallback.

All workflows retrieve evidence once and run inference sequentially. The previous
workflow model is unloaded before switching. Comparison retains two independent
answers; review displays both the original draft and an evidence-based revision.
The draft is untrusted input, and claim verification applies independently when enabled.
If the second generation fails, the first answer is retained with a visible error.
Model review does not establish factual correctness or improve accuracy by itself.
8B memory use, latency and answer quality still require a live pilot on the target Mac.

### Automatic routing policy v2

Automatic mode also routes explicit multipart tasks, multiple question marks, numbered
requests and current-information requests to the advanced model. Current-information
routing does not provide web access: unsupported facts must still be declined.
Simple definition-and-purpose questions can stay on the primary model.

If the primary answer has actual NLI counts for insufficient support, contradiction,
or conflicting evidence, automatic mode attempts one advanced review using the same
retrieved evidence. Both answers and independent verification results remain visible.
A failed advanced review retains the original; an unavailable advanced model produces
a warning. Verification errors alone, no-claim refusals and disabled verification do
not trigger review. This policy adds latency when it escalates and is not a correctness guarantee.

Run `.venv/bin/python -m scripts.evaluate_app_routing` to inspect 18 authored policy
cases across blockchain, English and grammar. These are regression examples, not
held-out factual-answer accuracy measurements. Restart the server and reload the UI
to activate these changes.

### Retrieval index reuse

The application retains at most one ordered document selection's FAISS/BM25 retriever,
only when it contains at most 3,000 chunks. Different questions reuse indexes, not
answers or evidence results. Larger selections still work without index retention.
Uploads/deletions clear the cache; SQLite database/WAL file signatures also detect
external writes. Document order is preserved to avoid changes in tied rankings.
The sequential application worker owns this cache.

Answer panels expose index setup and total retrieval times with a cache-hit indicator.
The health endpoint now reports application_build, routing_policy and prompt_profile
so restart verification does not depend only on visible controls. These are runtime
code identifiers, not a claim that all model answers are supported.

### Task workspace

The Task selector supports document Q&A, exam-style answers, revision notes, practice
quizzes, question selection, document comparison and code drafting. Detect study task
uses explicit wording rules; select a task manually when detection is ambiguous.
Document comparison requires at least two PDFs. Other study tasks require selected
PDFs and use the existing retrieval/model routing/verification pipeline. Summaries
cover retrieved excerpts rather than claiming exhaustive coverage of whole PDFs.
Quizzes are generated practice material, and question priority is not an exam prediction.

Task outputs are saved in a separate local artifacts SQLite database, preserving index
cache reuse. Each draft, review or comparison output is saved independently. Saved
outputs support text/PDF downloads, editing, revision browsing (latest 100 revisions
in the UI), and optimistic revision checks. Editing removes the prior verification
verdict from the new revision; it does not make edited text verified. Originals remain
available. PDF export includes source references, claim status, warnings and page
numbers; source passages remain inspectable in the answer interface.

Code drafting uses the selected model without document retrieval or two-model review.
Python fenced code receives syntax parsing only, not execution or correctness proof.
The editor's Run calculation button evaluates a limited language of numeric/text
constants, arithmetic, variable assignments and print. It does not run Python through
eval/exec, start subprocesses, read files, use the network, import modules or run loops.
General Python/shell execution and desktop application control are not connected.
Those categories need a tested isolation mechanism and specific application/action
integrations; this release must not be described as a general computer-control agent.
No model training or fine-tuning was performed.

New endpoints: GET /api/tasks (capabilities), POST /api/tasks (queued generation),
GET/POST /api/artifacts (saved text), GET /api/artifacts/{id}?revision=N,
GET /api/artifacts/{id}/pdf or /text, and POST /api/calculate (bounded calculation).
The existing /api/chat endpoint remains compatible. New controls require restarting
the server before refreshing the browser.

AI-assisted file revision is also available: load a saved output, select Revise selected
saved file, and describe the change in the question box. The model sees only that
saved text and the edit request. A new revision is saved only after complete generation;
old revisions remain available. AI editing has a conservative prompt-size bound; larger
files can be edited manually or split. Edited material is explicitly not reverified.

### Personal app handoffs

App connections recognizes WhatsApp, Safari, Google Chrome, Calculator, Claude,
ChatGPT and Antigravity IDE at known macOS application locations, checking their
bundle identifiers. Installed/launch available is not a logged-in API connection.
The panel cannot read app chats, contacts, browser tabs, IDE files or screen contents.

App handoff tasks accept explicit commands such as Open Safari, Open Calculator,
or Open Chrome https://example.com. They prepare a button; clicking it asks macOS
to open that fixed application. Only Safari/Chrome accept user-entered HTTP/HTTPS
URLs. Arbitrary app paths, shell arguments, custom protocols, file URLs and URLs
with embedded credentials are rejected. No language-model text can execute these actions.

Personal WhatsApp uses the official wa.me draft format. Enter a full international
recipient number and exact message, inspect the preview, then open the prepared link.
Opening the link shares those entered fields with WhatsApp. Verify the recipient
and press Send inside WhatsApp yourself. ATLAS cannot look up contact names,
send automatically or confirm message delivery. Changing draft fields clears the
old link. Numbers/messages are not written to a contact store or persisted by this feature.

GET /api/connections reports capabilities; POST /api/connections/launch opens a
supported app; POST /api/connections/whatsapp/draft prepares a link without sending.
These endpoints use the same loopback Host/Origin checks as the rest of the app.
Full internal app control, account/API access and general code execution remain unavailable.
Restart the server and reload before trying the new panel.

### Citation audit and development evaluation

Application answers use `grounded_v4_parts`, which explicitly asks
for source identifiers from the supporting block and preserves negation/conditions.
The verifier's original verdicts and thresholds remain unchanged. A separate audit
checks at most three flagged/uncited claims against at most three alternative
retrieved passages per claim. It shows possible citation mismatches, missing citations
or conflicting support without editing the answer or declaring it corrected.
No alternative found means only that the bounded checks found none, not that the
claim is false or absent from the whole document. Infrastructure failures are
reported separately. Source cards use the generator's canonical source map.
Saved artifacts retain the audit; PDF exports warn when citation inspection is
needed. Editing an output clears its old verification and audit results.

`evaluation/app_quality_v1.json` contains 12 source-checked cases and 16 required-fact
rubrics across blockchain, English and grammar. Human review is still pending.
The excerpts deliberately put supporting passages at different source positions.
This is a development set, not held-out evidence of general model accuracy.

Run `Evaluate Grounding.command` in Terminal for 48 trials (two models, two repeats,
12 cases), using identical prompts/evidence and baseline/advanced/advanced/baseline
blocks. Each block explicitly unloads the models then warms the selected one;
warm-ups and load timings are retained. Avoid simultaneous chatbot requests.
The runner evaluates fixed excerpts, not retrieval, and uses CPU NLI for diagnostics.
It saves model metadata, dataset/prompt hashes, answers, errors, citation audits,
and ungraded review fields under `.aeg_workspace/quality_evaluations/`.

Inspect `review.md`, source quotes in `manifest.json`, and detailed `results.jsonl`.
After a person reviews each answer, fill `human_review.json` with a reviewer name
and pass/fail/not_applicable for factual completeness, citation matching, missing
information handling, and unsupported additions. Run:

```bash
.venv/bin/python -m scripts.run_app_quality --summarize /absolute/path/to/run
```

Unreviewed entries remain pending and never count as correct. Complete generation,
valid citation syntax and NLI entailment are not human accuracy grades. Restart the
application to activate the new answer prompt and citation-audit interface.

The completed 48-trial development run and known limitations are documented in
`evaluation/latest_run_summary.md`. All factual/citation grades remain pending
human review; the audit cannot detect claims missed by the extractor.

### December application changes

Study tasks retain a leading match and sample other pages and documents within five passages. This can include off-topic pages and cannot guarantee full coverage. Native PDF extraction uses spatial sorting. Existing indexes keep their previous extraction. OCR can be slow on the first scanned page and unreadable pages are flagged. Tables and diagrams need manual checking.

The performance panel reports elapsed time inside the document answer service, excluding queueing, upload, artifact saving and browser rendering. Memory readings are Python process RSS at the start and end, excluding separate Ollama memory and transient peaks. See [the development review](evaluation/upgrade_review.md).

### Local chat interface and document analysis

Use + to open Documents, select an existing PDF or upload a new one. Enable image descriptions before uploading to run moondream:latest locally on up to six illustrated pages. Install the optional model with `ollama pull moondream`. Generated descriptions can contain errors. Check the original pages. Native ruled tables are extracted separately and skip captioning. Previously indexed PDFs retain their original text. Recent outputs opens saved revisions. Enter sends, Shift+Enter inserts a line, and Escape closes the mobile sidebar or editor.

Document answers report sampled Python and local Ollama RSS. The combined figure adds concurrent samples and may double count shared pages. Loaded model sizes from local Ollama appear separately and should not be added to RSS. Short peaks between samples may be missed.

Run `python -m scripts.tune_relevance` then `python -m scripts.reference_eval` from the project environment to reproduce the MiniLM scoring layer experiment. The checkpoint stays in .aeg_workspace/reference-ranker. The application retains the original reranker because the candidate tied its top-one results. The reference benchmark uses Python module documentation rendered into PDFs and measures page lookup only.

### General chat

Start a new chat without a PDF to use the selected Ollama model. The browser starts in ATLAS Auto. Select a specific model to override it. Selecting a document switches to study mode. General chat sends up to six recent general exchanges within 5,000 characters. Start a new chat for a fresh context. It has no document verification or web access. Read aloud requires an installed English voice exposed by the browser. For local American pronunciation hints, install the optional dictionary using `.venv/bin/python -m pip install --target .aeg_workspace/lexicon cmudict` before starting the app.

### Saved chats and streaming

Completed conversations are saved in IndexedDB in the current browser profile. Reopen them from the sidebar after refreshing. Use the same address each time (`http://127.0.0.1:8765` and `localhost` have separate storage). Search, rename, export or delete chats from the sidebar. Clearing site data removes local chats. Saved document outputs are managed separately.

Replies appear as Ollama generates them. Stop generation interrupts the stream and skips saving the partial reply to history. Model loading and document processing may take until the next cancellation check. Wait for the final response before relying on document citations.

### Offline voice

On a new Mac, run these commands from the project directory while online for initial setup.

```sh
brew install whisper-cpp
mkdir -p .aeg_workspace
curl -fL https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin -o .aeg_workspace/ggml-base.en.bin
```

Tap the microphone and grant permission. Speak in English for up to 45 seconds, then pause for two seconds or tap again. Whisper transcribes on this computer using a temporary audio file. Review the text and press Send. Speak replies requires a local English voice exposed by your browser. Switching tabs stops recording and playback.

Run `.venv/bin/python -m pytest -q tests/test_live_recovery.py` for offline failure tests.

### English dictionary

Choose **Dictionary** from the task menu and type a word or phrase such as `break the ice`. This mode works without Ollama. In General chat, try `Define serendipity`, `What does break the ice mean?` or `What does bank mean in “We sat on the river bank”?`. Direct lookups show up to six senses first and let you expand the others. Contextual questions send local dictionary excerpts to the selected model, whose interpretation can be wrong. Spelling, word forms and coverage vary.

To refresh the offline index from [Kaikki raw Wiktextract data](https://kaikki.org/dictionary/rawdata.html), run these commands from the project root.

```sh
mkdir -p .aeg_workspace
curl -fL https://kaikki.org/dictionary/raw-wiktextract-data.jsonl.gz -o .aeg_workspace/raw.gz
.venv/bin/python -m scripts.build_dictionary .aeg_workspace/raw.gz
```

The importer streams gzip or plain JSONL, filters for English entries with glosses, and replaces the existing SQLite index after a successful build. The download can be removed afterward. The local index and raw data are excluded from Git.

Dictionary text is adapted from English Wiktionary contributors via Kaikki and Wiktextract under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Entries link to the source page for attribution and history. Adaptations include filtering, grouping, formatting and selecting example sentences.

### Queue, recovery and chat controls

Send another message while an answer streams. Up to 20 requests, including active and paused ones, are stored in browser local storage on the current origin. The queue above the composer lets you open a request, move pending work with arrows or drag and drop, prioritize with ⇈, and cancel with ×. Estimates use past completed durations for the same task and model selection. They are approximate, particularly with Auto. Changing the order of questions within a conversation also changes their context.

ATLAS dispatches one generation at a time and can process independent Dictionary tasks in parallel. The server uses a bounded inference pool. Keep a tab open to dispatch queued requests. Closing the browser suspends dispatch and reopening the same address resumes it. Use a current browser supporting Web Locks, IndexedDB and EventSource. The server retains a limited number of recent job results in memory. Stable request IDs prevent duplicate execution during ordinary reconnects. When the server loses an interrupted chat or dictionary request, the browser restarts it from the beginning. Requests that could have saved a file pause for manual review when their status is unknown. Check Recent outputs before retrying. Persistent errors pause later requests in that conversation until retry or cancellation. Uploads and voice recordings are outside the persistent message queue.

Edit and Regenerate start a branch so the original remains in history. Branch keeps the selected answer too. Use feedback to mark favourites. In the sidebar, open a chat's menu to pin it, move it to a folder or archive it. Use the filter above chat history to retrieve it. Drafts are stored per conversation. Clearing site data removes browser history, drafts, preferences and the message queue.

Use Research settings → Model workflow → Compare answers to compare two chat models sequentially. Follow-ups use the first result. Choose the second model under Advanced model or leave it blank for automatic selection. Review mode is for document tasks. Auto uses rules for question length, coding, complexity and study prompts. It checks installed models and available RAM. It cannot guarantee the best model. A manual model selection takes precedence in single-model chat. General chat uses a 4,096 or 8,192 token context and a five-minute idle retention request. Power saving in preferences favours Qwen 4B CV in Auto chat and requests a one-minute idle timeout. Model loading is optional. Cache reuse for generative prompts is managed by Ollama. Only dictionary entries are explicitly cached by ATLAS to avoid stale conversational answers.

The interface uses local builds of markdown-it 14.1.1, highlight.js 11.11.1 and KaTeX 0.16.22, with license files under ui/static/vendor. Math uses native MathML rendering. No CDN is required at runtime.

Run `.venv/bin/python -m pytest -q tests` for the Python suite. With the optional Playwright Python package and Google Chrome installed, run `.venv/bin/python -m scripts.check_chat_queue` for an isolated browser restart and failure-recovery test. It injects two expected failures into a temporary server and uses no model weights or user chats.

### Memory, accuracy, code, voice and diagnostics

Open **Code Studio** or **Memory · Diagnostics** from the sidebar. To set up a fresh checkout, install the dependencies from requirements.txt in your virtual environment and run `.venv/bin/python -m scripts.setup_studio`. This downloads checksum-pinned [CPython for WASI](https://github.com/vmware-archive/webassembly-language-runtimes) and [Princeton WordNet](https://wordnet.princeton.edu/) through the NLTK data distribution. WordNet's license is extracted to .aeg_workspace/WordNet-LICENSE.txt. The dictionary and Whisper setups above are separate.

- **Memory** is opt-in across chats. Enter notes, enable the checkbox and save. Remember on a message opens the question for editing before saving. Notes are limited to 12,000 characters per scope with 1,600 characters per prompt and stored in the current browser origin. Erasing notes leaves prior messages intact. Within a conversation, ATLAS can retrieve up to four short excerpts from the preceding 100 older exchanges based on keyword relevance and recency. This extractive recap accompanies the existing six-turn window. Turn it off in Memory. Treat stored context as fallible. Code workspace prompts omit memory and previous conversation context.
- **Accuracy** features include bounded arithmetic, a warning for some requests for live information, WordNet synonym groups and spelling suggestions for missing entries. Select PDFs and choose Source excerpts for verbatim passages from the local index. Matches use retrieval and keyword overlap. OCR errors are possible. Find PDF evidence searches for the original question. An excerpt alone does not verify a claim. Use Document Q&A with claim checks for model-based verification.
- **Code Studio** opens from the sidebar or the Mac View menu (⌘⇧K). Import up to 100 UTF-8 source files of 64 KB each. Checked files provide AI context up to 8,500 serialized characters. Explain, Suggest fix, Write tests and Propose edit use the selected local model. Review replacements side by side. Accept updates the working copy only. Revert can undo the latest AI edit. Generated tests contain a snapshot of the active source. Inspect the code before running and regenerate tests after changing the source.
- **Git patch** exports all modified and new working copies. Use repository-relative names and open the repository root for correct paths. Check the patch in the target repository with `git apply --check atlas-project.patch`. Renames, deletions, staging and commits are outside Studio. No changes are written back to imported folders. Download work before reloading or quitting.
- **Run project** supports checked sibling modules such as `import helper` in Python or `require("./helper")` in JavaScript, with simple filenames and a combined 64 KB limit including the wrapper. **Preview** combines sanitized HTML and local CSS with a small QuickJS adapter for text and style updates by ID, class or tag. It does not implement a full browser DOM, network access or event loop.
- **Run isolated** executes one snippet at a time on explicit request. Python uses a CPython 3.12 WebAssembly module without preopened host directories, with a 96 MiB linear memory limit and a fuel budget. JavaScript runs in QuickJS with 32 MiB and a two-second engine limit. A subprocess deadline of 15 seconds and output cap of 16 KiB also apply. Scripts have no host packages, browser DOM, Node APIs or interactive input. The preview uses a script-disabled sandboxed frame. Do not rely on these tools to execute hostile programs.
- **Hands-free** starts from the Voice assistant panel in General chat with an empty queue and draft. Permit microphone access, then say “Hey ATLAS, define serendipity” without a long pause. The greeting is required by default. Optional follow-ups and explicit interruptions allow a question without it. Local Whisper transcribes speech before checking for the greeting. Accidental activation and missed phrases are possible. Playback uses a local browser voice when available. Use “Hey ATLAS, stop listening” while listening or click Stop voice. Leaving the tab ends the session.
- **Diagnostics** samples every three seconds while open. It shows recent server job counts, local dependencies, model names, memory, disk, generation rate, prompt tokens, first visible text and elapsed processing time where available. RSS is separate from GPU or unified model allocations. Download diagnostics exports metrics without prompts, replies or file contents. Recent server metrics reset on restart.

### Reviewed feedback and local Qwen adapters

Use **Teach** under a reply or open **Learning → Review rated replies**. Ratings remain in that browser or desktop profile. Review the question and ideal answer, remove private material, choose a purpose and press **Approve pair**. These pairs are stored locally in the server workspace under `learning/review.json`. Browser and desktop clients using the same server share approved pairs. Clearing chat history leaves approved pairs intact. Removing a pair clears candidate adapters derived from this review set.

**Train candidate** requires eight training pairs and four independent checks at minimum. One training pair is reserved for validation. Write separate, representative checks with short unambiguous answers. Avoid paraphrases of training items. ATLAS blocks repeated normalized questions but cannot ensure a genuine independent evaluation. The check compares greedy outputs of the same MLX base with and without the adapter. It counts exact matches after normalizing whitespace. An eligible adapter must reach at least 80%, outperform the baseline and preserve every passing baseline answer. These are local screening rules. A small test set does not establish broad accuracy or safety. More open-ended answers need human review. Keep the app open during training.

The bundled default base is [MLX Community Qwen3-4B-Instruct-2507-4bit](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit) at a fixed revision. Default training uses four LoRA layers, rank eight, a masked response loss, a 1,024-token limit per pair and up to 100 automatic steps. Bounded alternative configurations and additional MLX profiles are available in Learning. It never changes Ollama weights. **Enable candidate** makes ATLAS Personal available for General chat. **Disable personal model** restores regular model selection. The adapter runs in a separate local process and returns the completed text after generation. Loading it for each turn can take longer than a warm Ollama response.

Development setup on this Apple Silicon Mac uses Python 3.11 and macOS 27. Run `.venv/bin/python -m scripts.setup_learning` once while online. Run `.venv/bin/python -m scripts.check_learning` to train a temporary synthetic adapter and verify that it reloads without modifying live examples or deployed models.

### macOS application

This local Mac build uses a Swift AppKit window with a WKWebView frontend, native menus and file panels, and a bundled Python backend. It includes local MLX, dictionary, voice weights and code runtimes. It uses the Mac's installed Ollama models, whisper-cli and cached document models. The application is ad-hoc signed for local use. It is not a notarized distribution.

To rebuild, complete the Python, dictionary, voice, code studio and learning setup. Run `bash macos/stage.sh` after dependency or asset changes, then `bash macos/build.sh`. The verified application is written to `build/ATLAS.app`. Install it under your personal Applications folder. The build copies an explicit list of assets and leaves user documents, chats and reviewed adapters outside the app.

The desktop app reuses a compatible ATLAS server on port 8765 or starts one itself. The installed copy uses the workspace path in `~/Library/Application Support/ATLAS/workspace.txt` when present, with a local Workspace folder as fallback. Browser and desktop chat histories, drafts, memory and ratings are stored separately. Closing the last window quits the app and ends services it started. Open the app again to resume the local service. Startup logs are under `~/Library/Application Support/ATLAS/ATLAS.log`.
