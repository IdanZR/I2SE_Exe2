# System Logic, Permissions & Lifecycle Specification (`SYSTEM_LOGIC_SPEC.md`)

**Project:** I2SE Ex2 — Ariel University Academic Teaching & Classroom Intelligence Portal  
**Purpose:** Comprehensive behavioral specification defining the end-to-end business logic, CRUD lifecycles, state transitions, role-based authorization (RBAC), and edge-case handling for both **Students** and **Lecturers** across all five system modules.

---

## 1. Identity, Authentication & Role-Based Access Control (RBAC)

### 1.1 User Roles & Identification
Every authenticated HTTP request carries a server-issued opaque session token (via `HttpOnly; SameSite=Lax` cookie `smartclass_session` or `Authorization: Bearer <token>`) resolved by `SessionManager` (`app/auth.py`) after Login (`POST /api/auth/login`); client-forged role/email/IP headers are strictly ignored:
- **Lecturer (`role = "lecturer"`):** Recognized automatically via institutional lecturer email (`boaz@ariel.ac.il`, `lecturer@ariel.ac.il`, `admin@ariel.ac.il`) or verified Lecturer Passcode (`1234`). Holds full administrative, moderation, session-control, and export privileges across all 5 modules.
- **Student (`role = "student"`):** Identified by `(first_name, last_name, email)`. Automatically bound to their roster profile. Holds self-service privileges strictly scoped to **their own records** (cannot delete or modify another student's check-in, question, vote, or repository review).

### 1.2 Authorization Enforcement Rules
| Operation Category | Student | Lecturer | Backend Enforcement |
|---|---|---|---|
| Modify / delete **own** question or homework repo | Allowed | Allowed | Verified via `author_email == requester_email` |
| Modify / delete **another student's** question or repo | **Forbidden (`403`)** | Allowed | `PermissionError` $\to$ HTTP `403 Forbidden` |
| Open/close attendance, revoke check-in, manual mark | **Forbidden (`403`)** | Allowed | Requires `role == "lecturer"` |
| Create, close, reopen, reset, or delete polls | **Forbidden (`403`)** | Allowed | Requires `role == "lecturer"` |
| Create, edit, or delete lecture AI summaries | **Forbidden (`403`)** | Allowed | Requires `role == "lecturer"` |
| Delete any student from dynamic roster / upload roster | **Forbidden (`403`)** | Allowed | Requires `role == "lecturer"` |

---

## 2. Module 1 — Classroom Attendance & Dynamic Roster Logic

### 2.1 Session State Machine
- **`CLOSED` (Default on startup):** Students cannot check in (`400 Bad Request`). Students who already checked in prior to closing see a read-only confirmation of their verified seat; students who have not checked in see a real-time waiting notice.
- **`OPEN` (Triggered by Lecturer clicking "Open Attendance" or uploading a live classroom photo):** Students on the classroom Hotspot/LAN subnet (`NetworkGuard`) progress through the 3-step Wizard (Identity & Network Check $\to$ Interactive Photo Selection with Zoom Crop $\to$ Final Confirmation).

### 2.2 Complete Lecturer Logic (Module 1)
1. **Session Gate Control (`POST /api/attendance/toggle`, `POST /api/attendance/start`):** Open, close, or reset the active session and regenerate the ISO/IEC 18004 QR code.
2. **Dynamic Roster CRUD:**
   - **Upload CSV (`POST /api/roster/upload`):** Dynamically load any course roster (Hebrew/English columns).
   - **Add Student (`POST /api/roster/add`):** Add a new student mid-semester.
   - **Remove Student (`POST /api/roster/remove`):** Remove a student from the active course roster and clean up any associated check-in record.
3. **Attendance Resolution & Override Controls:**
   - **Revoke Check-In (`POST /api/attendance/revoke`):** When a seat collision occurs (e.g., two students claim Seat `#5`) or an erroneous check-in is spotted, the lecturer can revoke the invalid student's check-in directly from the table, immediately clearing the collision alert!
   - **Manual Mark Present (`POST /api/attendance/manual_mark`):** Handles real-world classroom edge cases (e.g., a student's phone battery died). The lecturer manually marks the student present (with an optional seat number and `Manual - Lecturer Verified` network tag).
4. **Cross-Validation Engine:** Dynamically recalculates `reported_count == photo_headcount`, `seat_collisions`, and `unverified_ip_attempts` after every check-in, revoke, manual mark, or cancellation.
5. **Spreadsheet Export (`GET /api/attendance/export`):** Exports UTF-8 BOM CSV compatible with Microsoft Excel.

### 2.3 Complete Student Logic (Module 1)
1. **Auto-Detected Network Verification:** Server evaluates `NetworkGuard.is_classroom_network(client_ip)` automatically. External IPs are blocked (`403 Forbidden`) from marking attendance while keeping Modules 2, 4, and 5 accessible from home.
2. **Self-Check-In & Seat Update (`POST /api/attendance/checkin`):** Student selects their seat pin on the classroom photo (verified visually via live `<canvas>` Zoom Crop). Submitting again updates their seat number cleanly without creating duplicate rows.
3. **Self-Cancellation (`POST /api/attendance/cancel_self`):** While the session is `OPEN`, a student may cancel their own check-in (e.g., if they checked in by mistake or want to clear their seat claim). Blocked once the lecturer closes the session.

---

## 3. Module 2 — Classroom Discussion & Q&A Forum Logic

### 3.1 Comment / Question Lifecycle & Rules
1. **Creation (`POST /api/comments`):**
   - Bound to `author_email`. Supports category tags (`שאלה על החומר`, `הצעה לשיפור`, `שאלה טכנית / מטלה`) and optional anonymity (`is_anonymous`).
   - **Zero Automatic Self-Likes:** Every new question starts strictly with `upvotes = 0` (`upvoters = set()`).
2. **Toggleable Single Like (`POST /api/comments/upvote`):**
   - Each authenticated user email may contribute at most `+1` vote per question.
   - Clicking the vote rail when not yet voted adds `email` (`+1`); clicking again removes `email` (`-1`, un-like).
3. **Edit Own Question (`POST /api/comments/edit`):**
   - Permitted **only** for the original author (`author_email == requester_email`) or the Lecturer. Updates `text` and `category` and marks `edited = True`.
4. **Delete Question (`POST /api/comments/delete`):**
   - Permitted for the **original author** (to withdraw their own question) or the **Lecturer** (moderation/spam removal). Returns `403 Forbidden` if another student attempts deletion.
5. **Lecturer Moderation (`POST /api/comments/resolve`):**
   - Pin/unpin important questions to the top of the board.
   - Toggle `resolved` status (`פתוחה` $\leftrightarrow$ `נענתה`).
   - Add, edit, or **clear/delete** an official lecturer answer (`clear_reply = True`).
6. **Client-Side Discovery:** Live full-text search, category filtering, status filtering (`הכל` / `פתוחות` / `נענו`), and sorting (`לפי דירוג` / `חדש ביותר`).

---

## 4. Module 3 — Live Classroom Polls Logic

### 4.1 Poll State Machine
- **`ACTIVE` (`is_active = True`):** Appears as the primary live poll; students can cast, switch, or cancel their vote in real time.
- **`CLOSED / LOCKED` (`is_active = False`):** Displayed with final percentages and vote counts; voting, switching, and cancelling are strictly rejected (`400 Bad Request`) by the backend.

### 4.2 Complete Lecturer Poll Logic
1. **Create Poll (`POST /api/polls`):** Launch from 1-click preset templates or custom dynamic option builder (add/remove option rows). Deactivates prior active poll automatically.
2. **Lock / Reopen Poll (`POST /api/polls/toggle_status`):**
   - Pause/close voting on the current active poll to lock final results.
   - Re-open a closed poll (or reactivate any past poll from the history list, which deactivates other polls).
3. **Reset Votes (`POST /api/polls/reset`):** Clear all votes and voter records on a poll (`votes = 0`, `voters = empty`) to re-run the same question cleanly.
4. **Delete Poll (`POST /api/polls/delete`):** Permanently delete the active poll or any poll in the history list. If the active poll is deleted, the view gracefully displays the empty state or allows activating another poll.

### 4.3 Complete Student Poll Logic
1. **Vote (`POST /api/polls/vote`):** Cast a single vote tied to `student_email`.
2. **Switch Vote:** Clicking a different option decrements the previous option by 1 and increments the newly selected option by 1 atomically.
3. **Cancel Vote (`cancel = True` or clicking the currently selected option again):** Removes the student's email from `voters` and decrements their option count by 1.

---

## 5. Module 4 — AI Lecture Video & Transcript Summaries Logic

### 5.1 Role Separation & Workflow
- **Lecturer Privileges:**
  - **Generate Summary (`POST /api/video/summarize`):** Paste transcript or upload a `.txt` / `.vtt` / `.srt` Zoom/Meet transcript file to produce a structured summary (`overview`, `key_concepts`, `questions_raised`, `action_items`).
  - **Edit Summary (`POST /api/video/edit`):** Refine title, executive overview, key concepts, or action items directly before students study from it.
  - **Delete Summary (`POST /api/video/delete`):** Remove draft or outdated summaries.
- **Student & Lecturer Consumption:**
  - Browse the clean lecture library with search, expand/collapse details, and **Export Study Sheet (`.md` / `.txt` download)** for offline exam preparation (accessible from home without Hotspot).

---

## 6. Module 5 — Deep LLM Homework Review & Cohort Comparison Logic

### 6.1 Remote-Accessible Workflow (Home & Classroom)
1. **Submit Single Repository (`POST /api/homework/review`):** Bound to `submitted_by_email`. Evaluates OOP Architecture, Documentation (SRS/SoW), and Testing scores (`0–100`), computes weighted overall score, strengths, and actionable improvements.
2. **Batch Upload Class Repo CSV (`POST /api/homework/batch` — Lecturer Only):** Upload a CSV list of student repositories (e.g., `data/sample_homework_repos.csv`) to automatically analyze and rank the entire class cohort in one action.
3. **Re-Analyze Repository (`POST /api/homework/review`):** Re-run evaluation after a student pushes improvements.
4. **Delete Review (`POST /api/homework/delete`):**
   - Lecturer can delete any repository entry from the cohort table.
   - Student can delete **only** their own submitted repository (`submitted_by_email == requester_email`).
5. **Cohort Filtering, Detail Inspector & Export (`GET /api/homework/export`):**
   - Search/filter by student name or URL.
   - Click any row to open a clean **Deep Review Detail Drawer/Modal** displaying full architectural breakdown and visual score bars.
   - Download the ranked cohort comparison report as a UTF-8 BOM CSV spreadsheet.
