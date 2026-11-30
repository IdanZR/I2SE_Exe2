# I2SE Ex2 — Vibe Coding & Deep Designing: KISS Web-Based Teaching Tool

An end-to-end, mobile-first, **KISS (Keep It Simple, Stupid)** web application and LLM-ready toolkit designed for university classroom teaching and remote student learning.

---

## 1. Problem Definition

Current online and classroom teaching tools (e.g., fragmented LMS platforms, manual attendance sheets, generic video auto-summaries) suffer from high friction, poor real-time engagement, and a lack of verifiable pedagogical automation:

1. **Attendance Verification vs. Spoofing:** Traditional self-reported QR/link attendance is easily spoofed by absent students receiving links over messaging apps, while biometric face recognition raises privacy concerns and requires pre-enrolled face datasets.
2. **Passive Classroom Communication:** Students hesitate to interrupt lectures or lack a structured channel to raise real-time/offline questions and upvote shared difficulties.
3. **High-Friction Polling:** Existing polling platforms require external setup rather than instant, on-the-spot comprehension checks inside the same web interface.
4. **Shallow Lecture Summaries:** Default auto-generated summaries fail to extract structured technical takeaways, student questions, and actionable follow-ups grounded strictly in the lecture content.
5. **Isolated Homework Grading:** Reviewing student GitHub repositories manually does not scale and lacks automated static/LLM code inspection and cross-student comparative benchmarking.

---

## 2. Project Scope & Key Design Innovations

This project implements a unified, lightweight **Tornado** web application (`app/`) with durable **SQLite** persistence (`app/storage.py`), server-side session RBAC (`app/auth.py`), and two responsive views (**Lecturer Dashboard** and **Student Mobile Web App**) covering five core features:

### Feature 1 (Main Feature): Hotspot-Gated, Session-Bound & Neural CV Cross-Validated Attendance
- **Dynamic Course Roster (`CSV` & Excel `.xlsx`):** Not hardcoded to any single class. Lecturers can upload any course roster (`CSV` or `.xlsx`), keyed strictly by unique `student_id` (preventing same-name overwrites), with automatic session/photo reset on course change.
- **Server-Authoritative Auth & Physical Classroom Network Gate (`SessionManager` + `NetworkGuard`):** Lecturers authenticate via server-issued opaque `HttpOnly`/`Bearer` tokens; only devices physically connected to the lecturer's classroom Hotspot/LAN (`request.remote_ip`) can submit `/api/attendance/checkin`, while QR codes cryptographically bind check-ins to the active `session_id` + `session_token`.
- **Genuine Pre-Trained Neural Headcount (`HeadcountService` — OpenCV YuNet ONNX):** Runs multi-scale + overlapping `2x2` tiled **OpenCV Zoo YuNet** (`app/models_cv/face_detection_yunet_2023mar.onnx`, 227 KB, 100% offline) to detect and number visible students (`#1 .. #N`), returning `0` on blank/adversarial images and never auto-opening or validating `0`-headcount photos.
- **3-Step Mobile Wizard, Privacy & Spreadsheet Export:** Students explicitly select their seat (with mobile zoom, row filter pills, and `<canvas>` portrait crop), receive privacy-scoped state payloads (`< 4 KB`, no peer PII, `ETag`-cached `/api/attendance/photo_image`), see honest collision alerts even after session close, and lecturers export Excel-compatible UTF-8 BOM `CSV` reports.

### Feature 2: Real-Time & Offline Comments / Suggestions Board
- Students submit named or anonymous questions in real time during class or offline from home, starting at `0` likes with toggleable single `+1` upvote per user, search/category filters, author/lecturer edit & delete, pinning, and official lecturer replies.

### Feature 3: On-the-Spot KISS Polls (In-App)
- Lecturers launch instant preset or custom polls (rejecting duplicate options with `400`), with live percentage bars, vote switching/cancellation, locking/reopening, vote reset, deletion, and poll history inside the web app.

### Feature 4: Honest ML / LLM Lecture Video & Transcript Summarizer
- Supports `.txt`/`.vtt`/`.srt` transcript upload (pure input-grounded **TF-Salience NLP** fallback + **Gemini 2.5 Flash** API with honest `engine_used` reporting) and direct video/audio recording upload (`.mp4`/`.webm`/`.mp3`/`.wav`/`.m4a` via Gemini multimodal API), plus lecturer editing and Markdown export.

### Feature 5: Real GitHub Homework Deep Review & Cross-Student Comparison
- Accessible **both in class and remotely from home** (not restricted by the classroom Hotspot gate).
- Strictly validates and canonicalizes `https://github.com/<owner>/<repo>` URLs, fetches real repository trees and raw `README`/source/test files via **GitHub REST API**, parses Python `ast` and multi-language code metrics (plus optional Gemini critique), displays the exact `files_inspected`, and exports ranked cohort CSV comparisons.

---

## 3. Hybrid Network Access Matrix (Classroom vs. Home)

| Feature | Inside Classroom (Lecturer Hotspot `192.168.137.x` / Local LAN) | Remote / Home / Campus Cafeteria (Public Internet URL) |
|---|---|---|
| **1. Attendance Check-In & Photo Box Claim** | **Allowed & Network-Verified** | **Locked (`403 Forbidden`)** — Requires physical classroom Hotspot |
| **2. Real-Time / Offline Comments & `+1` Upvotes** | **Allowed** (Live mode) | **Allowed** (Offline mode) |
| **3. On-the-Spot In-App Polls** | **Allowed** | **Allowed / Live View** |
| **4. Lecture Video / Transcript Summary** | **Allowed** | **Allowed** |
| **5. Real GitHub Homework Review & Comparison** | **Allowed** | **Allowed** |

---

## 4. Repository Documentation Map (Assignment To-Do Traceability)

| To-Do # | Deliverable | Document / Path |
|---|---|---|
| **1** | Problem definition & project scope | [`README.md`](README.md) |
| **3** | Technical-related tools report & reproducible benchmarks | [`docs/TOOLS_REPORT.md`](docs/TOOLS_REPORT.md) |
| **4** | Statement of Work (SoW) | [`docs/SoW.md`](docs/SoW.md) |
| **5** | Software Requirements Specification (SRS) | [`docs/SRS.md`](docs/SRS.md) |
| **6** | Main Use Cases (Client Stories) | [`docs/USE_CASES.md`](docs/USE_CASES.md) |
| **7 & 8** | Main Software Components, Class Diagrams & Sequence Diagrams | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| **9** | Testing Strategy (70 passing automated unit, security, CV, dual-listener, Option-3 Hotspot Gateway E2E, async concurrency, persistence & API tests) | [`docs/TESTING_STRATEGY.md`](docs/TESTING_STRATEGY.md) |
| **RBAC & CRUD** | Full System Logic, State Machines & Role Permissions Specification | [`docs/SYSTEM_LOGIC_SPEC.md`](docs/SYSTEM_LOGIC_SPEC.md) |
| **10–12** | KISS Tornado Web App Demo & 10-Minute Live Playbook | [`docs/CONCLUSION.md`](docs/CONCLUSION.md) & `app/` |

---

## 5. Quickstart: Installing, Running & Verifying

### 1. Install Dependencies
From the `Ex2_Teaching_Tool` directory:
```powershell
pip install -r requirements.txt
```

### 2. Launch the KISS Web Application (Dual-Surface Listeners — To-Do #10 & #11)
```powershell
python -m app.main
```
A single Tornado process starts **two listeners sharing the same `ApplicationContext` and SQLite database**:

| Entrypoint | Default Address | Available Features | Security Boundary |
| :--- | :--- | :--- | :--- |
| **Classroom / Hotspot** | `http://192.168.137.1:8000` (local lecturer: `http://127.0.0.1:8000`) | Attendance check-in, seat selection on photo, Lecturer Attendance & QR, plus Discussion, Polls, Summaries & Homework | Enforces Hotspot LAN IP (`NetworkGuard`), roster membership, and active QR `session_id` + `session_token` |
| **Public / Remote (Tunnel)** | `http://127.0.0.1:8001` (loopback only, exposed via Cloudflare Tunnel) | Live Discussion, Live Polls, Lecture Summaries & GitHub Homework Review | Server-side **`403 Forbidden`** on all `/api/attendance/*` and `/api/roster/*` routes; `/api/state` strips classroom photo, QR, token & roster PII and forces `is_classroom_network=false` even though `cloudflared` connects from `127.0.0.1` |

#### Exposing the Public Entrypoint over HTTPS (Cloudflare Tunnel)
Point Cloudflare Tunnel **only** to the public listener (`127.0.0.1:8001`), never to `:8000`:
```powershell
# Quick temporary HTTPS URL for live classroom demo:
cloudflared tunnel --url http://127.0.0.1:8001
```
- **Live Acceptance Check:**
  1. On a phone over cellular data, open the Cloudflare HTTPS URL → vote in an active poll and confirm the Attendance tab blocks check-in with instructions to connect to the classroom Hotspot and scan the QR.
  2. On a phone connected to the classroom Hotspot, scan the QR (`http://192.168.137.1:8000/...`) → select a seat and confirm the check-in appears immediately in the lecturer view.
#### Option B — 24/7 Render Cloud Portal + Local Hotspot Attendance Gateway (Recommended Production Architecture!)
Keeps the portal and central SQLite database online **24/7 on Render** while enforcing **strict Mobile Hotspot-only attendance** (blocking campus/home Wi-Fi `10.x.x.x` / `192.168.1.x` even when Windows Mobile Hotspot shares campus Wi-Fi!):
1. Deploy [`render.yaml`](render.yaml) on [render.com](https://render.com) (**New + → Blueprint → `IdanZR/zoomProject` → Apply**). Render runs in **`SMARTCLASS_SURFACE=gateway_cloud`** mode (`GET /healthz`).
2. During class, the Lecturer turns on **Windows Mobile Hotspot** and double-clicks **`start_hotspot_gateway.bat`** (`app/hotspot_gateway.py` on port `8765`).
3. The Render Lecturer Dashboard automatically detects the local gateway (`http://127.0.0.1:8765/status`) and projects a QR pointing to `http://192.168.137.1:8765/verify?...`.
4. Students on the Lecturer's Hotspot scan the QR → Gateway verifies strict Hotspot subnet (`192.168.137.0/24` / `172.20.10.0/24` / `192.168.43.0/24`, rejecting campus Wi-Fi with `403`), issues a **single-use HMAC-SHA256 ticket** (120s TTL, anti-WhatsApp replay), and redirects straight to Render to select their face/seat!
5. When attendance finishes, the Lecturer clicks **"סגירת נוכחות וכיבוי שער Hotspot"** right in the Render browser tab → local gateway stops cleanly while Render stays online 24/7 for Discussion, Polls, Lecture Summaries & Homework!
- **Configuration Env Vars:**
  - `SMARTCLASS_SURFACE`: `dual` (default local laptop: Classroom `:8000` + Public `127.0.0.1:8001`), `gateway_cloud` (Option 3: Render 24/7 + Local Hotspot Gateway), `cloud` (Render 1-URL with cellular Hotspot IP pinning), `public` (attendance always 403), or `classroom`.
  - `SMARTCLASS_GATEWAY_SECRET`: shared HMAC-SHA256 secret between Render and `start_hotspot_gateway.bat`.
  - `SMARTCLASS_DEMO_MODE=1` (default, lecturer passcode `1234`, DB `data/runtime/teaching_tool.db`) vs `SMARTCLASS_DEMO_MODE=0` (clean production mode, requires `LECTURER_PASSCODE`, disables `/api/attendance/simulate`, DB `data/runtime/teaching_tool_prod.db` or `SMARTCLASS_DB_PATH`; existing rows in the chosen DB file are preserved across restarts).
  - `SMARTCLASS_CLASSROOM_HOST` (`0.0.0.0`), `SMARTCLASS_CLASSROOM_PORT` (`8000`), `SMARTCLASS_PUBLIC_HOST` (`127.0.0.1`), `SMARTCLASS_PUBLIC_PORT` (`8001`), `SMARTCLASS_DISABLE_PUBLIC_LISTENER` (`0`).
  - Optional AI / GitHub env vars: `GEMINI_API_KEY`, `GITHUB_TOKEN`.

### 3. Run the Reproducible Automated Test Suite (70 Tests — To-Do #9)
```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```
