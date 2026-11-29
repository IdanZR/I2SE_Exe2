# I2SE Ex2 — Vibe Coding & Deep Designing: KISS Web-Based Teaching Tool

An end-to-end, mobile-first, **KISS (Keep It Simple, Stupid)** web application and LLM-ready toolkit designed for university classroom teaching and remote student learning.

---

## 1. Problem Definition

Current online and classroom teaching tools (e.g., fragmented LMS platforms, manual attendance sheets, generic video auto-summaries) suffer from high friction, poor real-time engagement, and a lack of deep LLM-driven pedagogical insights:

1. **Attendance Verification vs. Spoofing:** Traditional self-reported QR/link attendance is easily spoofed by absent students receiving links over messaging apps, while biometric face recognition raises privacy concerns and requires pre-enrolled face datasets.
2. **Passive Classroom Communication:** Students hesitate to interrupt lectures or lack a structured channel to raise real-time/offline questions and upvote shared difficulties.
3. **High-Friction Polling:** Existing polling platforms require complex setup rather than instant, on-the-spot comprehension checks inside the same web interface.
4. **Shallow Lecture Summaries:** Default auto-generated summaries (e.g., standard Zoom summaries) fail to extract structured technical takeaways, student questions, and actionable follow-ups.
5. **Isolated Homework Grading:** Reviewing student GitHub repositories manually does not scale and lacks automated architectural feedback and cross-student comparative analysis.

---

## 2. Project Scope & Key Design Innovations

This project designs and composes a unified, lightweight web application with two responsive views (**Lecturer Dashboard** for the classroom projector/laptop and **Student Mobile Web App** for smartphones/home browsers) covering five core features:

### Feature 1 (Main Feature): Hotspot-Gated & AI Headcount Cross-Validated Attendance
- **Dynamic Course Roster:** Not hardcoded to any single class. The lecturer can dynamically upload any course roster (`CSV` / `XLSX`) or manage student lists per course session.
- **Physical Classroom Network Gate (`NetworkGuard`):** During class, the lecturer enables a laptop **Mobile Hotspot** (or local classroom router subnet, e.g., `192.168.137.x`) and projects a session QR code. Only devices physically inside the classroom connected to the lecturer's Hotspot can access the attendance check-in endpoint—blocking students at home or elsewhere on campus (e.g., cafeteria).
- **Automated AI Headcount & Visual Seat Box Claiming:** The lecturer uploads a photo of the classroom. A Computer Vision / Vision-LLM pipeline automatically detects and counts every student in the room, drawing numbered bounding boxes (`#1 .. #N`) on the image.
- **Self-Report + Cross-Validation:** Students scan the QR code, check their name from the dynamic roster, and claim their numbered bounding box on the classroom photo. The system cross-validates:
  1. Network origin (Hotspot subnet verified).
  2. Total self-reported check-ins ($N_{\text{reported}}$) vs. AI headcount ($N_{\text{counted}}$).
  3. Duplicate or colliding bounding-box claims.
- **Spreadsheet Export:** One-click export to offline/online spreadsheet (`CSV` / Excel-compatible `.xlsx`) containing student details, check-in timestamps, network verification status, claimed seat box ID, and headcount cross-validation status.

### Feature 2: Real-Time & Offline Comments / Suggestions Board
- Students submit questions, comments, or course suggestions either **in real time** during the lecture or **offline from home** (named or anonymous).
- Fellow students can **upvote (`+1`)** existing comments so the lecturer immediately sees the most pressing topics on the dashboard.

### Feature 3: On-the-Spot KISS Polls (In-App)
- Lecturers launch instant polls using one-click templates or custom questions.
- Active polls appear directly **inside the Student Web App** (no external OS push notifications required), and live bar-chart results update in real time on the lecturer's screen.

### Feature 4: ML / LLM Lecture Video & Transcript Summarizer
- Lecturers upload a recorded class transcript or video/audio recording (from Zoom, Meet, or Google Classroom) and receive a structured LLM summary: core engineering concepts, code examples discussed, student Q&A highlights, and action items—available to students both in class and from home.

### Feature 5: Deep LLM Homework Review & Cross-Student Comparison
- Accessible **both in class and remotely from home** (not restricted by the classroom Hotspot gate).
- Students and lecturers submit one or more GitHub assignment repository URLs. The system fetches repository structure, `README.md`, tests, and source files, producing an LLM-driven deep architectural review (OOP design, modularity, testing coverage) alongside comparative benchmarking against peer submissions.

---

## 3. Hybrid Network Access Matrix (Classroom vs. Home)

To support both strict physical attendance verification in the classroom and full remote learning from home, the architecture enforces per-feature network policy:

| Feature | Inside Classroom (Lecturer Hotspot `192.168.137.x` / Local LAN) | Remote / Home / Campus Cafeteria (Public Internet URL) |
|---|---|---|
| **1. Attendance Check-In & Photo Box Claim** | **Allowed & Network-Verified** | **Locked** (Requires physical classroom Hotspot connection) |
| **2. Real-Time / Offline Comments & `+1` Upvotes** | **Allowed** (Live mode) | **Allowed** (Offline mode) |
| **3. On-the-Spot In-App Polls** | **Allowed** | **View-Only / Configurable** |
| **4. Lecture Video ML Summary** | **Allowed** | **Allowed** |
| **5. LLM Homework Deep Review & Comparison** | **Allowed** | **Allowed** |

---

## 4. Repository Documentation Map (Assignment To-Do Traceability)

| To-Do # | Deliverable | Document / Path |
|---|---|---|
| **1** | Problem definition & project scope | [`README.md`](README.md) |
| **3** | Technical-related tools report & real-life testing | [`docs/TOOLS_REPORT.md`](docs/TOOLS_REPORT.md) |
| **4** | Statement of Work (SoW) | [`docs/SoW.md`](docs/SoW.md) |
| **5** | Software Requirements Specification (SRS) | [`docs/SRS.md`](docs/SRS.md) |
| **6** | Main Use Cases (Client Stories) | [`docs/USE_CASES.md`](docs/USE_CASES.md) |
| **7 & 8** | Main Software Components, Class Diagrams & Sequence Diagrams | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| **9** | Testing Strategy (mapped to software components & classes — 26 passing tests) | [`docs/TESTING_STRATEGY.md`](docs/TESTING_STRATEGY.md) |
| **RBAC & CRUD** | Full System Logic, State Machines & Role Permissions Specification | [`docs/SYSTEM_LOGIC_SPEC.md`](docs/SYSTEM_LOGIC_SPEC.md) |
| **10–12** | KISS Web Application Demo (ISO/IEC 18004 QR, 3-Step Wizard) & Conclusion | [`docs/CONCLUSION.md`](docs/CONCLUSION.md) & `app/` |

---

## 5. Quickstart: Running the Web App & Automated Tests

### Launch the KISS Web Application (To-Do #10 & #11)
From the `Ex2_Teaching_Tool` directory:

```powershell
python -m app.main
```

Then open **`http://127.0.0.1:8000`** in your browser (or scan the projected QR code from a smartphone connected to the lecturer's Hotspot `http://192.168.137.1:8000`).

### Run the Automated Unit & Integration Test Suite (To-Do #9)

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

