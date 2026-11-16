# Main Use Cases & Client Stories (To-Do #6)

This document defines the primary client stories and structured use cases for **Lecturers** and **Students** across both classroom (Hotspot) and remote (home) environments.

---

## 1. User Personas (Actors)

1. **Lecturer (Dr. Boaz / Course Instructor):**
   - Runs the teaching application on their laptop in the lecture hall, projects the dashboard, opens a Mobile Hotspot for attendance verification, launches quick polls, and reviews class summaries and homework repositories.
2. **In-Class Student (Connected to Lecturer's Hotspot):**
   - Physically present in the lecture hall, connects their smartphone to the lecturer's Hotspot, scans the projected QR code to check in and claim their seat box on the classroom photo, votes in live polls, and raises questions.
3. **Remote / Home Student (Connected via External Internet):**
   - Studying from home (or sitting in the campus cafeteria outside the classroom Hotspot range). Uses the web application remotely for **Homework LLM Review (Feature 5)**, **Video Summaries (Feature 4)**, and **Offline Q&A (Feature 2)**, while being blocked by `NetworkGuard` from spoofing classroom attendance.

---

## 2. Client Stories (Agile Format)

- **CS-01 (Dynamic Roster Upload):** *As a lecturer teaching multiple courses, I want to upload a CSV/Excel student list for any class dynamically so that the attendance system works for any course without changing code.*
- **CS-02 (Hotspot + Photo Cross-Validated Attendance):** *As a lecturer, I want students to connect to my classroom Hotspot, scan a QR code, and mark themselves on the classroom photo while an AI model automatically counts heads in the photo, so that I can verify attendance in under 60 seconds and prevent remote spoofing.*
- **CS-03 (One-Click Spreadsheet Export):** *As a lecturer, I want to download a clean Excel/CSV spreadsheet of verified attendance at the end of class so I can keep accurate offline/online records.*
- **CS-04 (Upvoted Live & Offline Q&A):** *As a student who is shy during lectures or reviewing material at home, I want to post anonymous or named questions and upvote (`+1`) classmates' questions so the lecturer addresses the hardest topics first.*
- **CS-05 (In-App KISS Polling):** *As a lecturer, I want to trigger an instant comprehension poll that appears inside the student web app and displays a live bar chart on the projector without requiring complex third-party apps.*
- **CS-06 (Actionable Lecture Video Summary):** *As a lecturer and student, I want an LLM-generated structured summary of the recorded Zoom/Classroom lecture transcript that highlights key OOP concepts, code examples, and homework action items.*
- **CS-07 (Remote Deep Homework Review & Peer Comparison):** *As a student working from home (or a lecturer grading submissions), I want to submit my GitHub homework repository URL and receive a deep LLM architectural review compared against anonymized peer repositories.*

---

## 3. Detailed Use Case Specifications

### UC-01: Verify Classroom Attendance via Hotspot QR & AI Photo Headcount
- **Actors:** Lecturer, In-Class Student, `NetworkGuard`, `HeadcountService`
- **Preconditions:** Lecturer has uploaded or selected a dynamic course roster (`FR-01`) and enabled the laptop Mobile Hotspot (`192.168.137.1`).
- **Main Success Scenario:**
  1. Lecturer clicks **"Start Attendance Session"** and projects the generated QR code (`FR-02`).
  2. Lecturer snaps/uploads a photo of the classroom.
  3. `HeadcountService` detects all visible students, counts $N_{\text{counted}}$ heads, and renders numbered green bounding boxes (`#1 .. #N`) on the classroom photo (`FR-04`).
  4. In-class students connect to the classroom Hotspot, scan the QR code, select their name from the dynamic roster checkbox, and tap their numbered box (`#k`) on the photo (`FR-05`).
  5. `NetworkGuard` verifies that each student's request IP originates from the classroom Hotspot subnet (`192.168.137.0/24`) (`FR-03`).
  6. `AttendanceService` cross-validates $N_{\text{reported}} == N_{\text{counted}}$ with zero seat collisions and marks the session **Verified** (`FR-06`).
  7. Lecturer clicks **"Export CSV / Excel"** to download the attendance spreadsheet (`FR-07`).
- **Alternative / Security Flows:**
  - **AF-1 (Spoofing Attempt from Home or Cafeteria):** A student in the classroom sends a screenshot of the QR code via WhatsApp to a friend at home or in the cafeteria. If the friend uses the local Hotspot URL, the page does not load outside the 20m Hotspot range; if the friend accesses the public URL, `NetworkGuard` detects a non-Hotspot IP and blocks the check-in (`403 Forbidden`).
  - **AF-2 (In-Class Proxy / Seat Collision):** A student in class tries to check in twice (once for themselves and once for an absent friend). Even though both requests come from the Hotspot, either $N_{\text{reported}} > N_{\text{counted}}$ triggers a **Count Mismatch Alert** on the lecturer's screen, or claiming the same bounding box `#k` triggers a **Seat Box Collision Alert**.

---

### UC-02: Post & Upvote Real-Time / Offline Comments
- **Actors:** In-Class Student, Remote Student, Lecturer
- **Main Flow:**
  1. Student opens the **Q&A / Suggestions** tab on their smartphone (in class) or laptop (at home).
  2. Student enters a comment/suggestion, optionally toggles **"Post Anonymously"**, and submits (`FR-08`).
  3. Other students click the **`+1` Upvote** button on comments they also want answered (`FR-09`).
  4. The Lecturer Dashboard automatically sorts unresolved comments by upvote count descending.
  5. After addressing a question, the lecturer clicks **"Mark Resolved"**.

---

### UC-03: Launch & Vote in an On-the-Spot KISS Poll
- **Actors:** Lecturer, In-Class Student
- **Main Flow:**
  1. Lecturer navigates to the **KISS Polls** tab and clicks a 1-click preset (e.g., *"How clear was the SOLID Design Principles explanation?"*) or types a custom question.
  2. The active poll immediately appears inside the **Polls** view on the Student Web App (`FR-10`, `FR-11`).
  3. Students tap their chosen option; duplicate votes from the same student/session are prevented.
  4. Lecturer views the live percentage bar chart updating in real time on the projector.

---

### UC-04: Generate ML / LLM Summary of Recorded Class Video
- **Actors:** Lecturer, Student
- **Main Flow:**
  1. Lecturer uploads a Zoom/Meet transcript (`.txt` / `.vtt`) or lecture recording summary text in the **Video Summary** tab (`FR-12`).
  2. `LLMService` processes the transcript and extracts structured sections: *Executive Summary*, *Core Concepts Covered*, *Questions Raised in Class*, and *Action Items*.
  3. The summary is published to the web app so students studying from home can review it.

---

### UC-05: Run Deep LLM Homework Review & Cross-Student Comparison (From Home or Class)
- **Actors:** Remote Student (at home), Lecturer
- **Preconditions:** Accessible from any network (no Hotspot required, `FR-13`).
- **Main Flow:**
  1. User opens the **Homework Deep Review** tab from home and selects/inputs their GitHub assignment repository URL alongside peer repository URLs (or loads the class assignment repo CSV).
  2. `HomeworkReviewService` fetches repository metadata (`README.md`, Python files, test files, commit structure) (`FR-14`).
  3. `LLMService` produces a structured engineering evaluation (Architecture & OOP Score, Documentation Score, Testing Score, Detailed Feedback) and a side-by-side comparison table against the class cohort.
