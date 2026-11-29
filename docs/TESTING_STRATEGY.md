# Testing Strategy & Class Verification Matrix (To-Do #9)

This document defines the multi-layered testing strategy for the KISS Web-Based Teaching Tool, explicitly mapping every software component and low-level class from [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) to **61 reproducible automated unit, security, concurrency, persistence, computer vision, and HTTP integration tests** in `tests/`.

---

## 1. Testing Pyramid & Principles

1. **Unit Tests (Domain & Service Classes):**
   - Test each domain service (`NetworkGuard`, `RosterService`, `HeadcountService`, `AttendanceService`, `EngagementService`, `LLMService`, `SessionManager`, `SQLiteStore`) in isolation with deterministic assertions.
2. **Security, RBAC & Privacy Tests (`tests/test_security_sprint1.py`):**
   - Verify unauthenticated calls receive `401 Unauthorized`.
   - Verify students attempting to forge `X-User-Role: lecturer` or `X-Simulated-IP` headers are rejected with `403 Forbidden` across all 20 lecturer endpoints.
   - Verify student `/api/state` contains zero peer roster PII and zero embedded base64 photos, and `/api/attendance/photo_image` enforces `ETag` (`304 Not Modified`) and closed-session blocking (`403`).
3. **Computer Vision & Adversarial Negative-Control Tests (`tests/test_headcount.py`):**
   - Verify OpenCV YuNet multi-scale detection on `data/classroom_photo.jpg` (detects 34 visible faces with valid in-bounds boxes and confidence $\ge 0.55$).
   - Verify spatial generalization on horizontally flipped and left/right half-cropped photos.
   - Verify **strict 0 detections** on solid gray images, 4:3 two-color adversarial images, synthetic skin-colored ellipses, and random noise — and verify `0`-detection photos never auto-open attendance or report `0 vs 0` as a 100% verified match.
4. **Integrity, `.xlsx`, SQLite Persistence & AI Honesty Tests (`tests/test_sprint3_integrity.py`, `tests/test_sprint4_ai_honesty.py`):**
   - Verify expired QR `session_id` / `session_token` links are rejected (`400`), explicit seat selection is required, seat collisions remain flagged after session close, same-name students with distinct IDs do not overwrite each other, `.xlsx` rosters import cleanly, roster switches reset session/photo state, duplicate poll options return `400`, and all state survives simulated server restarts via SQLite.
   - Verify invalid GitHub URLs return `400`, trailing slashes canonicalize to identical scores and single entries, real AST analysis separates rich vs. empty repositories, photosynthesis transcripts never hallucinate OOP/Hotspot text, Gemini failures label fallback honestly, and video/audio uploads validate API availability and multimodal responses.

---

## 2. Class-to-Test Traceability Matrix (61 Automated Tests)

| Component / Class (`docs/ARCHITECTURE.md`) | Key Methods Tested | Test Suite File | Automated Test Count & Specific Verification Cases |
|---|---|---|---|
| **`SessionManager` & Auth/Privacy** (`app/auth.py`, `app/main.py`) | `create_session()`, `get_session()`, `revoke_session()`, `require_lecturer()` | `tests/test_security_sprint1.py` | **5 tests:** `401` unauthenticated rejection; `403` on all 20 lecturer endpoints with forged headers; student PII minimization; `ETag`/`304` cached photo streaming; logout token revocation. |
| **`NetworkGuard`** (`app/network_guard.py`) | `is_classroom_network()`, `verify_attendance_access()` | `tests/test_network_guard.py` | **4 tests:** Accepts Windows Hotspot `192.168.137.0/24` and local LAN/localhost; rejects external public IPs (`84.108.x.x`); explicit remote mode blocks localhost demo. |
| **`HeadcountService` & `BoundingBox`** (`app/headcount_service.py`) | `detect_and_annotate()`, `_detect_faces_multiscale()`, `_nms_merge()` | `tests/test_headcount.py` | **6 tests:** Real YuNet detection on `classroom_photo.jpg`; spatial generalization (flip + left/right crops); solid gray $\to 0$; adversarial 4:3 two-color $\to 0$; synthetic skin ellipses & noise $\to 0$; zero-headcount never auto-opens or marks 100% match. |
| **`RosterService` & `AttendanceService`** (`app/roster_service.py`, `app/attendance_service.py`) | `load_from_csv_text()`, `load_from_xlsx_bytes()`, `check_in()`, `cross_validate()`, `export_csv()` | `tests/test_attendance_and_roster.py` | **4 tests:** Dynamic multi-course roster switching; exact match & UTF-8 BOM CSV export; seat collision detection; blocked remote IP attempt counting. |
| **`AttendanceService`, `RosterService`, `EngagementService`, `SQLiteStore`** | QR binding, explicit seat guard, `.xlsx` parser, `reset_for_new_roster()`, `SQLiteStore.save_context()/load_context()` | `tests/test_sprint3_integrity.py` | **8 tests:** Stale QR rejection; explicit seat selection required; collision state persists after close; same-name distinct-ID isolation; roster switch resets photo/session; `.xlsx` Excel import; duplicate poll option `400`; full SQLite restart persistence. |
| **`EngagementService` & `LLMService`** (`app/engagement_service.py`, `app/llm_service.py`) | `add_comment()`, `upvote_comment()`, `create_poll()`, `vote_poll()`, `summarize_transcript()`, `review_repository()` | `tests/test_engagement_and_llm.py` | **5 tests:** 0 initial likes + toggleable single like; live/offline sorting; poll vote & unvote; transcript summarization; homework deep review & peer comparison. |
| **`LLMService` (AI Honesty & GitHub AST)** (`app/llm_service.py`) | `canonicalize_github_url()`, `_analyze_repo_payload()`, `_extractive_summarize()`, `summarize_media()` | `tests/test_sprint4_ai_honesty.py` | **7 tests:** Rejects invalid URLs (`400`); trailing-slash canonicalization; rich vs. empty repo AST score separation; photosynthesis transcript (zero OOP/Hotspot hallucination); honest Gemini failure fallback label; multimodal `.mp4` upload path. |
| **`AttendanceService` Photo Replacement Guard** (`app/attendance_service.py`, `app/main.py`) | `record_photo_headcount(reset_session=...)`, `AttendancePhotoHandler` | `tests/test_sprint6_photo_integrity.py` | **2 tests:** Rejects photo upload with `409 Conflict` when check-ins exist (leaving session closed & uncorrupted); explicit `reset_session=True` opens a new session with fresh QR and zero orphaned seats. |
| **Async Non-Blocking Tornado Executor & Race Guard** (`app/main.py`, `app/llm_service.py`) | `run_blocking()`, async `HomeworkReviewHandler` / `AttendancePhotoHandler` / `VideoSummaryHandler` | `tests/test_sprint7_async_nonblocking.py` | **3 tests:** Verifies concurrent `/api/state`, `/api/polls/vote`, and `/api/attendance/checkin` finish immediately while slow GitHub review (1.2s) or CV inference (0.8s) runs in background worker threads; verifies switching courses mid-CV-upload rejects the stale Course A photo with `409` without opening Course B. |
| **Passcode, Roster Separation, Mandatory QR & Clean Prod Mode** (`app/auth.py`, `app/main.py`) | `_valid_lecturer_passcodes()`, `require_qr_token`, `require_roster_membership`, `demo_mode=False`, `resolve_runtime_db_path()` | `tests/test_sprint8_hardening.py` | **5 tests:** Custom `LECTURER_PASSCODE` disables all built-in codes; student login never auto-enrolls strangers into course roster (`403` on check-in); missing QR token rejected (`400`); production clean mode starts empty, isolates its SQLite path (`teaching_tool_prod.db` / `SMARTCLASS_DB_PATH`), and disables simulations. |
| **Tornado HTTP API Controller** (`app/main.py`) | All REST endpoints (`/api/*`) | `tests/test_api.py` | **12 tests:** End-to-end HTTP login, closed-gate enforcement, Hotspot vs. remote `403`, single-like enforcement, remote homework/comments, CSV export, lecturer passcode, cancel/revoke/manual mark, comment RBAC, poll lifecycle, summary/homework CRUD, blank photo upload guard. |

---

## 3. Running the Complete Reproducible Test Suite

Run all **61 automated unit & HTTP integration tests** from the `Ex2_Teaching_Tool` root directory:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

Validate frontend JavaScript syntax:

```powershell
node --check app/static/app.js
```
