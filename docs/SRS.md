# Software Requirements Specification (SRS)

**Status:** Approved Architecture & Implementation Contract  
**Project:** I2SE Ex2 — KISS Web-Based Teaching Tool  

---

## 1. Purpose & System Overview

This Software Requirements Specification (SRS) defines the functional (`FR`) and non-functional (`NFR`) requirements for the Web-Based Teaching Tool. The system provides two synchronized browser interfaces—a **Lecturer Dashboard** (projected in class or operated on the lecturer's laptop) and a **Student Mobile Web Application** (accessed via smartphone in class or browser at home)—enforcing physical classroom presence for attendance via Hotspot subnet verification and AI photo headcounting while keeping offline learning tools accessible from home.

---

## 2. Functional Requirements

### 2.1 Feature 1 (Primary): Dynamic Attendance, Hotspot Gate & AI Headcount Cross-Validation

| ID | Requirement | Acceptance Criteria / Verification |
|---|---|---|
| **FR-01** | **Dynamic Course Roster Management:** The system shall allow the lecturer to dynamically upload any course roster (`CSV` or `XLSX`) or add/remove students at runtime without hardcoding a specific class list. Supported columns include `student_id` (optional), `name`, `email` (optional), and `group`. | Roster upload/parse unit tests (`test_attendance_and_roster.py`) with varying CSV schemas and Hebrew/English names. |
| **FR-02** | **Session QR Code Generation:** When an attendance session is opened, the system shall generate a dynamic QR code encoding the classroom check-in URL and an active session token (`session_id`, `token`). | QR payload & token validation tests (`test_attendance_and_roster.py`). |
| **FR-03** | **Classroom Hotspot Network Gate (`NetworkGuard`):** Attendance check-in requests shall be inspected by `NetworkGuard`. Only requests originating from the lecturer's classroom Hotspot subnet (`192.168.137.0/24`), configured local classroom LAN subnet, or loopback (`127.0.0.1` for local lecturer testing) shall be permitted to mark attendance. Requests arriving from external public IPs (e.g., home or campus cafeteria cellular/Wi-Fi) shall be rejected with a clear message (`403 Forbidden: Classroom Hotspot connection required`). | Subnet verification unit & API tests (`test_network_guard.py`, `test_api.py`) simulating Hotspot vs. external public IPs. |
| **FR-04** | **Automated Classroom Photo Headcount:** The lecturer shall be able to upload or capture a classroom photograph. The `HeadcountService` shall detect students in the image, return the total count $N_{\text{counted}}$, and produce an annotated image where each detected student is enclosed in a numbered bounding box (`#1 .. #N`). | Real classroom photo benchmark (`docs/TOOLS_REPORT.md`) and `HeadcountService` unit tests (`test_headcount.py`). |
| **FR-05** | **Student Checkbox & Interactive Seat Box Claiming:** After scanning the QR code on the classroom Hotspot, the student selects their name from the dynamic roster checkbox/selector and taps/selects their numbered bounding box (`#k`) on the annotated classroom photo. | Check-in workflow tests (`test_attendance_and_roster.py`). |
| **FR-06** | **Cross-Validation & Collision Detection:** The `AttendanceService` shall cross-validate self-reported check-ins ($N_{\text{reported}}$) against the AI photo headcount ($N_{\text{counted}}$) and detect: (a) count mismatch ($N_{\text{reported}} \neq N_{\text{counted}}$), (b) seat box collision (two students claiming the same box `#k`), and (c) unverified network attempts. | Cross-validation status and collision alerts verified in `test_attendance_and_roster.py`. |
| **FR-07** | **Spreadsheet Export (`CSV` / `XLSX`):** The lecturer shall be able to export the session attendance report as a UTF-8 BOM `CSV` (Excel-compatible for Hebrew/English) containing Student Name, Status (`Present - Verified`, `Absent`, `Conflict`), Check-In Time, Client IP / Network Status, Claimed Seat Box `#`, and Session Summary metrics ($N_{\text{roster}}, N_{\text{reported}}, N_{\text{counted}}$). | Spreadsheet export parser test (`test_attendance_and_roster.py`). |

### 2.2 Feature 2: Real-Time & Offline Comments / Suggestions Board

| ID | Requirement | Acceptance Criteria / Verification |
|---|---|---|
| **FR-08** | **Live & Offline Comment Submission:** Students shall be able to submit comments, questions, or suggestions both during class (Hotspot) and offline from home (Public URL). Submissions may carry the student's name or be marked **Anonymous**. | Comment creation & anonymity tests (`test_engagement_and_llm.py`). |
| **FR-09** | **Peer Upvoting (`+1`) & Lecturer Resolution:** Students shall be able to upvote (`+1`) existing comments so popular questions bubble to the top of the Lecturer Dashboard. The lecturer shall be able to mark comments as `Answered/Resolved`. | Upvote sorting and resolution state tests (`test_engagement_and_llm.py`). |

### 2.3 Feature 3: On-the-Spot KISS Polls (In-App)

| ID | Requirement | Acceptance Criteria / Verification |
|---|---|---|
| **FR-10** | **Instant Poll Creation:** The lecturer shall be able to launch an on-the-spot poll using either 1-click preset templates (e.g., *"Comprehension Check"*, *"Lecture Pace"*) or custom question/options. | Poll creation and activation tests (`test_engagement_and_llm.py`). |
| **FR-11** | **In-App Student Voting & Live Distribution:** Active polls shall appear directly inside the Student Web App (without requiring OS push notifications). Each student can vote once per poll, and the Lecturer Dashboard displays real-time vote counts and percentages. | Single-vote enforcement and tally calculation tests (`test_engagement_and_llm.py`). |

### 2.4 Feature 4: ML / LLM Class Video & Transcript Summary

| ID | Requirement | Acceptance Criteria / Verification |
|---|---|---|
| **FR-12** | **Structured Lecture Summarization:** The lecturer shall upload a lecture transcript or video/audio metadata (from Zoom, Meet, or Classroom). The `LLMService` shall generate a structured pedagogical summary containing: (1) Executive Overview, (2) Key Technical Concepts, (3) Student Questions & Clarifications, and (4) Action Items / Homework Reminders. | Summarization output schema tests (`test_engagement_and_llm.py`). |

### 2.5 Feature 5: Deep LLM Homework Review & Cross-Student Comparison

| ID | Requirement | Acceptance Criteria / Verification |
|---|---|---|
| **FR-13** | **Remote-Accessible Homework Repository Analysis:** Accessible both in class and from home (bypassing `NetworkGuard` Hotspot restriction), students and lecturers can submit a GitHub repository URL or upload a list of assignment repositories (`CSV`). | Public network access verification for `/api/homework/*` endpoints (`test_api.py`). |
| **FR-14** | **Deep Code Review & Peer Comparison:** The `HomeworkReviewService` shall inspect repository metadata/files (`README.md`, code structure, test presence) and generate an LLM-backed evaluation covering OOP/OOD quality, documentation, testing, strengths/weaknesses, and a comparative matrix against peer repositories in the class. | Multi-repo comparison and structured score breakdown tests (`test_engagement_and_llm.py`). |

---

## 3. Non-Functional Requirements

- **NFR-01 (KISS Usability & Zero-Install Mobile UI):** The student interface must load in any standard mobile browser (iOS Safari / Android Chrome) in under 2 seconds with zero app-store installation.
- **NFR-02 (Bilingual / RTL Support):** The web interface and exported spreadsheets must cleanly support both Hebrew (RTL) and English text.
- **NFR-03 (Headcount Latency):** Processing a classroom photograph ($1200 \times 1600$ px) and generating the annotated bounding-box image must complete in under 3 seconds on a standard laptop CPU.
- **NFR-04 (Graceful LLM Fallback):** When an external LLM API key (`GEMINI_API_KEY`) is configured, `LLMService` uses Gemini 2.5 Flash; when offline or without an API key during local testing, `LLMService` provides a deterministic local heuristic/template analyzer so the demo and unit tests never fail due to network outages.
- **NFR-05 (Modularity & Testability):** Business logic services (`SessionManager`, `RosterService`, `NetworkGuard`, `HeadcountService`, `AttendanceService`, `EngagementService`, `LLMService`, `SQLiteStore`) must be decoupled from HTTP transport (`Tornado`) and covered by automated `unittest` / `AsyncHTTPTestCase` suites.
