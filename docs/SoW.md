# Statement of Work (SoW)

**Project Title:** KISS Web-Based Teaching & Classroom Intelligence Tool (Ex2)  
**Course:** Introduction to Software Engineering (OOP / OOD) — Ariel University  
**Date:** November 2026  

---

## 1. Background & Objectives

University lectures and homework workflows currently rely on disconnected tools that either introduce excessive administrative overhead or fail to leverage modern Computer Vision and Large Language Models (LLMs). The objective of this project is to design, document, validate, and compose an end-to-end **KISS (Keep It Simple, Stupid)** web application that works seamlessly in a live classroom demo (via mobile phones and lecturer laptop) as well as remotely from home for offline learning tasks.

---

## 2. Scope of Work

The work package comprises system design, real-world tool benchmarking, object-oriented architecture specification, automated verification, and composition of a working web application supporting five core capabilities:

1. **Dynamic, Spoof-Resistant Attendance System (Primary Feature):**
   - Support dynamic course rosters (`CSV` / `XLSX` upload per course/class, not hardcoded to a fixed student list).
   - Restrict attendance check-in strictly to students connected to the lecturer's physical classroom network (**Mobile Hotspot / Local Router Subnet**) via QR code projection.
   - Perform automatic student headcount from a classroom photograph using Computer Vision / Vision-LLM, rendering numbered bounding boxes (`#1 .. #N`) around detected students.
   - Cross-validate self-reported student check-ins and interactive seat/box claims against the AI headcount, exporting the final verified record to an online/offline spreadsheet (`CSV` / `XLSX`).
2. **Real-Time & Offline Student Comments / Suggestions Board:**
   - Enable students to post questions and suggestions during class or offline from home (named or anonymous) and upvote (`+1`) peer posts.
3. **On-the-Spot KISS Polls:**
   - Allow lecturers to trigger instant comprehension polls that appear directly within the student web app interface and render live bar-chart distributions.
4. **ML / LLM Class Video Summarization:**
   - Process recorded lecture transcripts or media (from Zoom, Meet, or Google Classroom) into structured, pedagogical summaries superior to generic auto-summaries.
5. **Deep LLM Homework Review & Peer Comparison:**
   - Allow students and teachers (including remotely from home) to analyze assignment GitHub repositories and generate deep LLM feedback with cross-student architectural comparisons.

### Out of Scope (Per Assignment Guidelines)
- Direct API integration with institutional Moodle, Zoom live streams, or university ERP (*Meida Ishi*).
- Biometric facial recognition or persistent storage of biometric templates.
- Native iOS/Android store binaries (delivered as a zero-install responsive mobile web application).

---

## 3. Deliverables & Milestones

| Milestone | Deliverable | Description | Target To-Do |
|---|---|---|---|
| **M1 — Project Initiation & Scope** | `README.md`, `docs/SoW.md` | Repository initialization, problem statement, scope definition, and Statement of Work. | To-Do #1, #2, #4 |
| **M2 — Requirements & Use Cases** | `docs/SRS.md`, `docs/USE_CASES.md` | Functional (`FR`) & Non-Functional (`NFR`) requirements, network access matrix, and client stories. | To-Do #5, #6 |
| **M3 — Architecture & OOD Diagrams** | `docs/ARCHITECTURE.md` | High-level software components, low-level UML Class Diagrams, and Sequence Diagrams. | To-Do #7, #8 |
| **M4 — Testing Strategy & Tools Report** | `docs/TESTING_STRATEGY.md`, `docs/TOOLS_REPORT.md` | Component-mapped testing strategy and empirical benchmark of CV headcount & LLM tools on real classroom data. | To-Do #3, #9 |
| **M5 — Web App Composition & Verification** | `app/`, `tests/`, `docs/CONCLUSION.md` | Working KISS web application (Tornado + SQLite + Mobile/Lecturer UI), 51 automated unit/integration tests, and 10-minute class demo script & conclusion. | To-Do #10, #11, #12 |

---

## 4. Technical Assumptions & Constraints

1. **Hybrid Network Topology:**
   - During the live lecture, the lecturer opens a laptop **Mobile Hotspot** (or connects to the classroom subnet) for attendance verification, while a public URL / tunnel allows students at home to access offline features (Homework Review, Video Summary, Offline Comments).
2. **Design-First Philosophy:**
   - Emphasis is placed on clean modular boundaries, well-documented interfaces, and composing proven open-source/API tools rather than reinventing low-level ML models from scratch.
3. **10-Minute Live Demo Readiness:**
   - Every workflow must execute within seconds on standard classroom hardware and mobile browsers without requiring student account pre-registration.

---

## 5. Acceptance Criteria

- All 12 assignment To-Do items are traceable to version-controlled documents, diagrams, and code commits.
- The AI headcount module accurately processes the provided Ariel University classroom photo and highlights detected students with numbered bounding boxes.
- The attendance cross-validator accurately flags discrepancies between self-reported check-ins, claimed seat boxes, and the automated photo headcount, and exports a clean spreadsheet.
- Unit and integration tests cover all core software components defined in the architecture specification.
