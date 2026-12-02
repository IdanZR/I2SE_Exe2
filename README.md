# I2SE Ex2 — Vibe Coding & Deep Designing: KISS Web-Based Teaching Tool

An end-to-end, mobile-first, **KISS (Keep It Simple, Stupid)** web application and LLM-ready toolkit designed for university classroom teaching and remote student learning.

> **Live 24/7 Web App:** **[https://ariel-smartclass.onrender.com/](https://ariel-smartclass.onrender.com/)**  
> *(No installation required for students or lecturers. Demo lecturer passcode: `1234`, or use the in-app **"כניסה להדגמה"** quick-login links. Note: Render's free tier may take ~30–50 seconds to wake up on the first visit after inactivity.)*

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
- **Dynamic Course Roster (`CSV` & Excel `.xlsx`) + Structured Email Management:** Not hardcoded to any single class. Lecturers can upload any course roster (`CSV` or `.xlsx`), add students via a structured form with required academic email validation and duplicate-email protection, edit emails inline, search/filter by attendance status, and switch courses with automatic session/photo reset (keyed strictly by unique `student_id`).
- **Server-Authoritative Auth & Physical Classroom Network Gate (`SessionManager` + `NetworkGuard`):** Lecturers authenticate via server-issued opaque `HttpOnly`/`Bearer` tokens; only devices physically connected to the lecturer's classroom Hotspot/LAN (`request.remote_ip`) can submit `/api/attendance/checkin`, while QR codes cryptographically bind check-ins to the active `session_id` + `session_token`.
- **Genuine Pre-Trained Neural Headcount (`HeadcountService` — OpenCV YuNet ONNX):** Runs multi-scale + overlapping `2x2` tiled **OpenCV Zoo YuNet** (`app/models_cv/face_detection_yunet_2023mar.onnx`, 227 KB, 100% offline) to detect and number visible students (`#1 .. #N`), returning `0` on blank/adversarial images and never auto-opening or validating `0`-headcount photos.
- **3-Step Mobile Wizard, Projector Mode, Privacy & Spreadsheet Export:** Compact mobile UI (`93.6px` sticky header, above-the-fold login, photo-first seat selection with zoom, row filter & `<canvas>` portrait crop shown after selection), `1280×720` full-screen Projector QR mode, privacy-scoped state payloads (`< 4 KB`, no peer PII, `ETag`-cached `/api/attendance/photo_image`), honest collision alerts even after session close, and Excel-compatible UTF-8 BOM `CSV` export.
- **Non-Blocking Async Execution & Concurrency Safety:** Blocking GitHub REST/AST reviews, Gemini API calls, and OpenCV YuNet face detection run off the Tornado `IOLoop` (`ThreadPoolExecutor`), with optimistic `expected_session_id` concurrency guards preventing in-flight course-switch race conditions (`409 stale_session`) and explicit confirmation before replacing a photo with active check-ins.

### Feature 2: Real-Time & Offline Comments / Suggestions Board
- Students submit named or anonymous questions in real time during class or offline from home, starting at `0` likes with toggleable single `+1` upvote per user, search/category filters, author/lecturer edit & delete, pinning, and official lecturer replies.

### Feature 3: On-the-Spot KISS Polls (In-App)
- Lecturers launch instant preset or custom polls (rejecting duplicate options with `400`), with live percentage bars, vote switching/cancellation, locking/reopening, vote reset, deletion, and poll history inside the web app.

### Feature 4: Honest ML / LLM Lecture Video & Transcript Summarizer
- Supports `.txt`/`.vtt`/`.srt` transcript upload (pure input-grounded **TF-Salience NLP** fallback + **Gemini 2.5 Flash** API with honest `engine_used` reporting) and direct video/audio recording upload (`.mp4`/`.webm`/`.mp3`/`.wav`/`.m4a` via Gemini multimodal API), plus lecturer editing and Markdown export.

### Feature 5: Real GitHub Homework Deep Review & Cross-Student Comparison
- Accessible **both in class and remotely from home** (not restricted by the classroom Hotspot gate).
- **Assignment-Agnostic Code & Documentation Quality Review:** Strictly validates and canonicalizes `https://github.com/<owner>/<repo>` URLs (updating existing entries cleanly on resubmission without duplicates), fetches real repository trees and raw `README`/doc/source/test files in parallel via **GitHub REST API**, parses Python `ast` and multi-language code metrics, and evaluates any repository strictly on **code quality & modularity**, **documentation & text clarity**, and **testing** (never tied to a single assignment template).
- **Live In-App AI Key Configuration (`POST /api/ai/config`):** Lecturers can paste a free **Gemini API Key** (and optional **GitHub Token**) directly inside the Homework tab — activating **Gemini 2.5 Flash** immediately for both Homework Reviews and Lecture Summaries (text/video/audio) without restarting the server (strictly Lecturer-only `403` for students; raw keys are never echoed back). Displays the exact `files_inspected`, auto-opens the full report modal, and exports ranked cohort CSV comparisons.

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
| **9** | Testing Strategy (73 passing automated unit, security, CV, dual-listener, Option-3 Hotspot Gateway, AI config, roster email & API tests) | [`docs/TESTING_STRATEGY.md`](docs/TESTING_STRATEGY.md) |
| **RBAC & CRUD** | Full System Logic, State Machines & Role Permissions Specification | [`docs/SYSTEM_LOGIC_SPEC.md`](docs/SYSTEM_LOGIC_SPEC.md) |
| **10–12** | KISS Tornado Web App Demo & 10-Minute Live Playbook | [`docs/CONCLUSION.md`](docs/CONCLUSION.md) & `app/` |

---

## 5. Quickstart: Accessing the Live App, Classroom Operation & Local Verification

### Option 1 (Primary — Recommended): Direct Access via the Live 24/7 Cloud App

Everyone (students at home or in class, and lecturers) accesses the live deployed site directly — **no installation, no `git clone`, and no local server required**:

- **Live URL:** **[https://ariel-smartclass.onrender.com/](https://ariel-smartclass.onrender.com/)**
- **Demo Access:** Lecturer passcode `1234` (or click **"כניסה להדגמה"** on the login screen for 1-click Lecturer / Student demo login).
- *(Note: Because the app runs on Render's free tier, the very first request after an idle period may show "Application loading" for ~30–50 seconds while the server wakes up.)*

#### How to Use It (Zero-Code Flow)
1. **Remote & 24/7 Features (Discussion, Polls, Lecture Summaries & GitHub Homework Review):**
   - Students and lecturers simply open **[https://ariel-smartclass.onrender.com/](https://ariel-smartclass.onrender.com/)** from any phone or computer (home, campus Wi-Fi, or cellular data). All non-attendance features work 24/7.
2. **In-Class Hotspot-Verified Attendance (Lecturer — 3 Simple Steps):**
   - **Step 1:** Log in as Lecturer at **[https://ariel-smartclass.onrender.com/](https://ariel-smartclass.onrender.com/)**. While the local Hotspot Activator is offline, **"פתיחת רישום נוכחות"** and **"תצוגת הקרנה (QR)"** stay **automatically locked** so attendance cannot be opened without physical classroom Hotspot verification.
   - **Step 2:** Turn on **Windows Mobile Hotspot** on the classroom laptop, click **"הורדת מפעיל הנוכחות למחשב"** inside the Lecturer Dashboard (`GET /api/gateway/download`, Lecturer-only `403` for students) to download `SmartClass_Hotspot.bat` (self-contained, pure Python 3 stdlib — requires **no repo clone** and **no `pip install`**, pre-configured with the live Render URL & HMAC secret), and double-click it (following the in-app 3-step Setup Guide).
     - *(One-time Windows note: allow inbound TCP port `8765` when Windows Firewall prompts — or via PowerShell Admin: `New-NetFirewallRule -DisplayName "SmartClass Hotspot 8765" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow -Profile Any`.)*
   - **Step 3:** The Render dashboard automatically detects the local activator (`http://127.0.0.1:8765/status`), unlocks attendance opening, and projects a QR pointing to `http://192.168.137.1:8765/verify?...`. Students connected to the Lecturer's Hotspot scan the QR → the local activator verifies strict Hotspot subnets (`192.168.137.0/24` / `172.20.10.0/24` / `192.168.43.0/24`, rejecting campus/home Wi-Fi `10.x.x.x` / `192.168.1.x` with `403`), issues a **single-use HMAC-SHA256 ticket** (120s TTL, nonce-protected against WhatsApp forwarding), and redirects straight to Render (`POST /api/attendance/redeem_hotspot_ticket`) to select their face/seat.
3. **Finishing Attendance:**
   - Click **"סגירת נוכחות וכיבוי המפעיל"** right in the Render browser tab → the local activator shuts down cleanly (`POST http://127.0.0.1:8765/shutdown`, loopback-only) while **[https://ariel-smartclass.onrender.com/](https://ariel-smartclass.onrender.com/)** stays online 24/7 for everything else.

---

### Option 2 (For Developers / Graders): Local Installation, Automated Tests & Self-Hosting

You only need the steps below if you want to run the **73 automated tests** locally, inspect/develop the code on your own machine, or deploy your own Render instance.

#### Prerequisites
- **Python 3.10+** (tested on Python 3.12) and `pip`.

#### 1. Clone & Install Dependencies
```powershell
git clone https://github.com/IdanZR/I2SE_Exe2.git
cd I2SE_Exe2

# Optional (recommended): create & activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```
*(No external native build tools or API keys are required to install and run all 73 tests or the local server; `opencv-python-headless` and the 227 KB YuNet ONNX model are included offline.)*

#### 2. Run the Reproducible Automated Test Suite (73 Tests — To-Do #9)
```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

#### 3. Optional: Run Locally on Your Own Machine (Development / Offline Demo)
```powershell
python -m app.main
```
Open **`http://127.0.0.1:8000`** in your browser (demo lecturer passcode: `1234`).
In local `dual` mode, a single Tornado process starts **two listeners sharing the same `ApplicationContext` and SQLite database**:

| Entrypoint | Default Address | Available Features | Security Boundary |
| :--- | :--- | :--- | :--- |
| **Classroom / Hotspot** | `http://192.168.137.1:8000` (local lecturer: `http://127.0.0.1:8000`) | Attendance check-in, seat selection on photo, Lecturer Attendance & QR, plus Discussion, Polls, Summaries & Homework | Enforces Hotspot LAN IP (`NetworkGuard`), roster membership, and active QR `session_id` + `session_token` |
| **Public / Remote (Optional Tunnel)** | `http://127.0.0.1:8001` (loopback only) | Live Discussion, Live Polls, Lecture Summaries & GitHub Homework Review | Server-side **`403 Forbidden`** on all `/api/attendance/*` and `/api/roster/*` routes; `/api/state` strips classroom photo, QR, token & roster PII and forces `is_classroom_network=false` |

*(Note: Running locally does **not** provide 24/7 remote internet access on its own — exposing `:8001` remotely requires an active tunnel such as `cloudflared tunnel --url http://127.0.0.1:8001` and only stays up while your computer is running. For permanent 24/7 access, use the live Render deployment in **Option 1**, or deploy your own copy via [`render.yaml`](render.yaml) on [render.com](https://render.com) → **New + → Blueprint → `IdanZR/I2SE_Exe2` → Apply**.)*

#### Configuration Environment Variables
- `SMARTCLASS_SURFACE`: `gateway_cloud` (production 24/7 Render + Local Hotspot Activator, configured in [`render.yaml`](render.yaml)), `dual` (default local laptop: Classroom `:8000` + Public `127.0.0.1:8001`), `cloud` (Render 1-URL with cellular Hotspot IP pinning), `public` (attendance always `403`), or `classroom`.
- `SMARTCLASS_GATEWAY_SECRET`: shared HMAC-SHA256 secret between Render and the downloaded/local Hotspot Activator.
- `SMARTCLASS_DEMO_MODE=1` (default, lecturer passcode `1234`, DB `data/runtime/teaching_tool.db`) vs `SMARTCLASS_DEMO_MODE=0` (clean production mode, requires `LECTURER_PASSCODE`, disables `/api/attendance/simulate`, DB `data/runtime/teaching_tool_prod.db` or `SMARTCLASS_DB_PATH`; existing rows in the chosen DB file are preserved across restarts).
- `SMARTCLASS_CLASSROOM_HOST` (`0.0.0.0`), `SMARTCLASS_CLASSROOM_PORT` (`8000`), `SMARTCLASS_PUBLIC_HOST` (`127.0.0.1`), `SMARTCLASS_PUBLIC_PORT` (`8001`), `SMARTCLASS_DISABLE_PUBLIC_LISTENER` (`0`).
- Optional AI / GitHub env vars: `GEMINI_API_KEY`, `GITHUB_TOKEN` (can also be configured live by the Lecturer inside the Homework tab via `POST /api/ai/config`).

---

## 6. Known Field Limitations & Final Project Engineering Roadmap

### Windows / Mobile Hotspot Concurrent Client Limit (30+ Student Classrooms)
- **OS Hardware Limit:** While the application servers (Tornado + `ThreadingHTTPServer`) easily handle 30–100+ concurrent requests in milliseconds, **Windows 10/11 Mobile Hotspot enforces a built-in operating-system cap of 8 simultaneous Wi-Fi clients** (and smartphone hotspots typically allow 5–10 simultaneous clients). Therefore, in a classroom of 30+ students, all 30 phones cannot remain connected to a laptop's Windows Mobile Hotspot at the exact same second.
- **Current Mitigation (Ex2 — Wave Check-In):** Because Option 3 redeems and binds the single-use `hotspot_ticket` to the student's server-side session on Render immediately upon scanning the QR (~3–5 seconds), students do **not** need to stay on the Hotspot while choosing their seat on the photo — they can disconnect immediately after verification to free a slot for the next wave of students (allowing 30 students to verify within ~1–2 minutes).
- **Planned Engineering Solution (Final Project / מטלת הגמר):** A dedicated high-capacity classroom networking solution for **simultaneous 30–60+ student check-ins without wave queuing** (e.g., integrating a dedicated portable classroom Wi-Fi AP/router supporting 32–64+ concurrent clients or institutional classroom network verification) is planned and will be engineered in the **Final Project**.
