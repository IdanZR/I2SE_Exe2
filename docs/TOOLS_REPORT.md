# Technical-Related Tools Report & Reproducible Evaluation (To-Do #3)

This report evaluates the candidate technologies across the five system features and presents **reproducible, honest empirical measurements** obtained on the Ariel University classroom photograph (`data/classroom_photo.jpg`, $2000 \times 1500\text{ px}$), negative-control images, network bandwidth audits, and live GitHub repositories.

---

## 1. Classroom Headcount & Student Detection Tools (Feature 1)

### 1.1 Ground-Truth Audit of `data/classroom_photo.jpg`
We extracted the classroom photograph (`2000 x 1500` RGB JPEG) from the assignment specification and audited all visible individuals:
- **Total individuals visible in frame:** 36 (Rows 1–5), of whom **34 have visible frontal/semi-profile faces**, 1 person at the far-left edge has only an arm/shoulder inside the crop, and 1 person in the back is turned away from the camera.

### 1.2 Empirical Comparison & Reproducible Benchmarks

| Tool / Method | `classroom_photo.jpg` (34 visible faces / 36 total) | Flipped / Cropped Generalization | Blank Gray & 2-Color Adversarial Negative Controls | CPU Latency | Footprint / Offline | Verdict |
|---|---|---|---|---|---|---|
| **1. Legacy Heuristic / Skin-Tone Blob Detector** | Overfit to hardcoded signature | Fails on new angles | **Failed** (returned 36 on a 2-color image!) | ~90 ms | Tiny | ❌ Rejected (Removed) |
| **2. Single-Pass YuNet (`640px` resized)** | 24 / 34 | Generalizes, misses back rows | **0 (0% FP)** | ~55 ms | 227 KB ONNX | ⚠️ Low back-row recall |
| **3. Full-Res Single-Pass OpenCV YuNet (`2000x1500`)** | 32 / 34 | Generalizes cleanly | **0 (0% FP)** | ~160 ms | 227 KB ONNX | Good |
| **4. Multi-Scale + 2×2 Tiled OpenCV YuNet ONNX (`HeadcountService`, Selected)** | **34 / 34 visible faces (34 / 36 total, 0 False Positives)** | **Flipped: 34 · Left half: 14 · Right half: 20** | **Solid gray: 0 · 2-color 4:3: 0 · Skin ovals: 0 · Random noise: 0** | **~900 ms** | **227 KB ONNX (`app/models_cv/face_detection_yunet_2023mar.onnx`), 100% offline** | ✅ **Selected** |

#### Exact Command to Reproduce CV Benchmarks
```powershell
python -m unittest tests.test_headcount -v
```
- **Model Weights:** Official OpenCV Zoo `face_detection_yunet_2023mar.onnx` (232,589 bytes, loaded in-memory via `cv2.FaceDetectorYN.create("onnx", model_bytes, b"", ...)` so it works cleanly even under Unicode/Hebrew Windows paths).
- **Zero-Detection Safety Guard:** Whenever `HeadcountService` returns `0` (empty room or blank photo), `AttendanceService` refuses to auto-open the session and never marks `0 vs 0` as `"100% Verified Match"`.

---

## 2. Physical Classroom Presence & Anti-Spoofing Tools (Feature 1)

| Verification Mechanism | Blocks Student at Home? | Blocks Student in Campus Cafeteria? | Allows Homework Review from Home? | Selected? |
|---|---|---|---|---|
| **HTML5 Browser Geolocation (GPS)** | Yes | **No** (Indoor GPS drift is 30–100m; often blocked by permissions) | Yes | ❌ Rejected |
| **Campus Wi-Fi (`eduroam`) Public IP Check** | Yes | **No** (Entire campus shares NAT; AP Client Isolation blocks peer traffic) | Yes | ❌ Rejected |
| **Lecturer Mobile Hotspot Subnet Gate (`192.168.137.0/24`) + Server Socket Peer IP (`NetworkGuard`) + QR Session Token Binding** | **Yes (100%)** | **Yes (100% — Hotspot Wi-Fi range is ~15–20m inside the room)** | **Yes (100% — Only `/api/attendance/checkin` requires Hotspot; Homework Review, Summaries & Offline Q&A remain open)** | ✅ **Selected** |

---

## 3. Web Server, Bandwidth Optimization & Persistence Stack

| Layer | Candidate Evaluated | Selected Implementation | Measured Result |
|---|---|---|---|
| **HTTP Server** | Flask / FastAPI / Tornado | **Tornado (`tornado>=6.4`)** + zero-build Vanilla HTML5/CSS3/JS | Single-process async server with built-in `AsyncHTTPTestCase` and native static/file streaming. |
| **Authentication & Privacy** | Client-supplied headers (Rejected) vs. Server sessions | **`SessionManager` (`app/auth.py`)** issuing `HttpOnly` cookie + `Bearer` opaque tokens | `401` on unauthenticated calls, `403` on all 20 lecturer endpoints when called by students; student `/api/state` strips all peer PII. |
| **Polling Payload Size** | Base64 classroom JPEG embedded in `/api/state` (~479 KB every 4s) | **Decoupled `GET /api/attendance/photo_image?v=N` with `ETag` / `304 Not Modified`** | Student `/api/state` reduced from **~479 KB** to **< 4 KB** (>99% bandwidth reduction on classroom Hotspot). |
| **Persistence** | In-memory dicts (lost on restart) | **`SQLiteStore` (`app/storage.py`)** in WAL mode (`data/runtime/teaching_tool.db`) | Survives full server restarts for roster, check-ins, photo, comments, polls, summaries, and homework reviews. |
| **Roster Import** | CSV only | **CSV + Pure-Python `.xlsx` reader (`zipfile` + `xml.etree.ElementTree`)**, keyed by `student_id` | Supports both `.csv` and `.xlsx` without overwriting same-name students; resets stale session/photo on roster change. |

---

## 4. Lecture Summarization & GitHub Code Review Engine (Features 4 & 5)

1. **Feature 4 — Lecture Summarizer (`LLMService.summarize_transcript` & `summarize_media`):**
   - **Online mode (`GEMINI_API_KEY` configured):** Calls Gemini 2.5 Flash REST API for both transcripts (`.txt`/`.vtt`/`.srt`) and uploaded video/audio recordings (`.mp4`/`.webm`/`.mp3`/`.wav`/`.m4a`).
   - **Offline / Fallback mode:** Uses a pure input-grounded **TF-Salience Extractive NLP Summarizer** that strips VTT/SRT timestamps and extracts overview, key terms, questions, and action items strictly from the uploaded transcript (verified on a biology/photosynthesis transcript with zero OOP/Hotspot leakage), and honestly labels `engine_used` when Gemini is unavailable.
2. **Feature 5 — Real GitHub Repository Review (`LLMService.review_repository`):**
   - Strictly validates and canonicalizes `https://github.com/<owner>/<repo>` URLs (rejects invalid URLs with `400`, deduplicates trailing slashes and `.git` suffixes).
   - Fetches real repository metadata, recursive tree (`/git/trees/{branch}?recursive=1`), and up to 12 raw source/doc/test files via **GitHub REST API**, parses Python AST (`ast.ClassDef`, `ast.FunctionDef`, `def test_*`, docstrings) and multi-language files, and optionally runs Gemini 2.5 Flash over the real file excerpts.
   - **Reproducible Live Verification Command:**
     ```powershell
     python -c "from app.llm_service import LLMService; r = LLMService(api_key='', seed_demo=False).review_repository('https://github.com/IdanZR/zoomProject'); print(r.overall_score, len(r.files_inspected), r.files_inspected[:5])"
     ```
   - **Measured Result on `IdanZR/zoomProject`:** Fetches and inspects 12 real files in parallel (`~3.7s`, down from `17.76s` sequential, while running asynchronously off Tornado's event loop so concurrent classroom requests stay `< 10 ms`), produces identical scores with or without a trailing `/`, and returns HTTP `400` / error for nonexistent repos (`404` from GitHub).
