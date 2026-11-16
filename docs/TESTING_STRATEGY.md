# Testing Strategy & Class Verification Matrix (To-Do #9)

This document defines the multi-layered testing strategy for the KISS Web-Based Teaching Tool, explicitly mapping every software component and low-level class from [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) to automated unit, security, and end-to-end integration tests.

---

## 1. Testing Pyramid & Principles

1. **Unit Tests (Domain & Service Classes):**
   - Test each service class (`NetworkGuard`, `RosterService`, `HeadcountService`, `AttendanceService`, `EngagementService`, `LLMService`) in complete isolation with deterministic inputs.
2. **Security & Boundary Tests:**
   - Verify that `NetworkGuard` permits classroom Mobile Hotspot IPs (`192.168.137.x`), classroom LAN IPs (`192.168.1.x`), and localhost (`127.0.0.1`), while strictly rejecting external public IPs (`84.108.x.x`, `8.8.8.8`) on `/api/attendance/checkin`.
   - Verify that remote/home requests (`84.108.x.x`) **are allowed** on `/api/homework/compare`, `/api/video/summarize`, and `/api/comments`.
3. **Computer Vision Ground-Truth Tests:**
   - Verify `HeadcountService.detect_and_annotate()` on the real Ariel University classroom image (`data/classroom_photo.jpg`), asserting that all **36 students** receive valid, non-empty numbered `BoundingBox` instances (`#1 .. #36`) and a valid annotated JPEG image is produced.
4. **End-to-End HTTP API Integration Tests:**
   - Exercise the full HTTP lifecycle from dynamic CSV roster upload $\to$ session start $\to$ classroom photo upload $\to$ Hotspot student check-in $\to$ seat collision detection $\to$ Excel/CSV spreadsheet export.

---

## 2. Class-to-Test Traceability Matrix (Addressing To-Do #7 & #8 Classes)

| Component / Class (`docs/ARCHITECTURE.md`) | Key Methods Tested | Test Suite File | Specific Verification Cases |
|---|---|---|---|
| **`NetworkGuard`** (`app/network_guard.py`) | `is_classroom_network()`, `verify_attendance_access()` | `tests/test_network_guard.py` | • Accepts Hotspot subnet `192.168.137.0/24` (e.g., `192.168.137.45`).<br>• Rejects external home/cafeteria IPs (`84.108.12.34`, `142.250.1.1`).<br>• Handles simulated network mode toggle (`hotspot` vs. `remote`) for live class demo. |
| **`RosterService` & `StudentRecord`** (`app/roster_service.py`, `app/models.py`) | `load_from_csv_text()`, `add_student()`, `get_roster()` | `tests/test_attendance_and_roster.py` | • Dynamic loading of different course CSV rosters (not fixed to one class).<br>• Handles UTF-8 BOM, Hebrew/English student names, and flexible column headers.<br>• Rejects empty/malformed CSVs gracefully. |
| **`HeadcountService` & `BoundingBox`** (`app/headcount_service.py`, `app/models.py`) | `detect_and_annotate()` | `tests/test_headcount.py` | • Runs on real `data/classroom_photo.jpg` ($2000\times 1500$) and verifies $N_{\text{counted}} = 36$ numbered boxes (`#1 .. #36`).<br>• Verifies box coordinates lie strictly within image bounds $0 \le x_1 < x_2 \le W$, $0 \le y_1 < y_2 \le H$.<br>• Tests synthetic classroom images of arbitrary resolution. |
| **`AttendanceService`, `AttendanceCheckIn` & `ValidationReport`** (`app/attendance_service.py`) | `start_session()`, `record_photo_headcount()`, `check_in()`, `cross_validate()`, `export_csv()` | `tests/test_attendance_and_roster.py` | • Verifies QR session creation.<br>• Verifies `is_count_matched == True` when $N_{\text{reported}} == N_{\text{counted}}$ and zero collisions.<br>• Detects seat box collision when two students claim box `#5`.<br>• Detects count mismatch when $N_{\text{reported}} \neq N_{\text{counted}}$.<br>• Verifies UTF-8 BOM CSV spreadsheet export content. |
| **`EngagementService`, `CommentItem` & `Poll`** (`app/engagement_service.py`) | `add_comment()`, `upvote_comment()`, `resolve_comment()`, `create_poll()`, `vote_poll()` | `tests/test_engagement_and_llm.py` | • Named vs. Anonymous comment creation (`live` and `offline` modes).<br>• Deduplicated `+1` upvoting per voter and descending upvote sorting.<br>• Instant KISS poll creation, single-vote enforcement per student, and live percentage calculation. |
| **`LLMService`, `LectureSummary` & `RepoReviewResult`** (`app/llm_service.py`) | `summarize_transcript()`, `review_repository()`, `compare_repositories()` | `tests/test_engagement_and_llm.py` | • Generates structured `LectureSummary` from recorded class transcript.<br>• Generates `RepoReviewResult` scores (`oop_score`, `docs_score`, `tests_score`) and multi-student comparative matrix (`compare_repositories()`). |
| **HTTP Web Controller** (`app/main.py`) | All REST endpoints (`/api/*`) | `tests/test_api.py` | • Full HTTP status & JSON contract verification, including `403 Forbidden` when checking in from a remote home network vs. `200 OK` when using Homework Review from home. |

---

## 3. Running the Automated Test Suite

Run all unit and integration tests from the `Ex2_Teaching_Tool` root directory:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```
