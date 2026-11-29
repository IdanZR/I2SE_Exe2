# Software Architecture, Components, Class & Sequence Diagrams (To-Do #7 & #8)

This document specifies the high-level software components (To-Do #7) and the low-level UML Class Diagrams and Sequence Diagrams (To-Do #8) for the KISS Web-Based Teaching Tool.

---

## 1. Main Software Components (To-Do #7)

The system follows a clean **Layered Service-Oriented Architecture** separating the responsive Web UI, the **Tornado** async HTTP API Controller layer (`app/main.py`) with server-side session authentication (`SessionManager`), durable local persistence (`SQLiteStore`), and decoupled domain services:

```mermaid
flowchart TD
    subgraph Client_Layer["Client Layer (Zero-Install Web Browsers)"]
        LecturerUI["Lecturer Dashboard UI (Laptop / Projector)"]
        StudentClassUI["In-Class Student Mobile UI (Connected via Hotspot)"]
        StudentHomeUI["Remote Student UI (Connected from Home)"]
    end

    subgraph API_Layer["API, Session Auth & Access Control Layer (Tornado)"]
        Router["REST API Controller (app/main.py)"]
        AuthMgr["SessionManager (HttpOnly / Bearer Tokens & RBAC)"]
        NetGuard["NetworkGuard (Socket Peer IP Hotspot Verifier)"]
    end

    subgraph Service_Layer["Core Domain Services & Persistence"]
        RosterSvc["RosterService (Dynamic CSV / Excel .xlsx, keyed by student_id)"]
        AttendSvc["AttendanceService (QR Token Binding, Check-In, Collision & CSV Export)"]
        HeadcountSvc["HeadcountService (OpenCV YuNet ONNX Multi-Scale Neural Detector)"]
        EngageSvc["EngagementService (Live/Offline Q&A & Duplicate-Safe KISS Polls)"]
        LLMSvc["LLMService (Input-Grounded Summarizer & GitHub REST + AST Code Reviewer)"]
        QREnc["QREncoder (ISO/IEC 18004 Reed-Solomon SVG Generator)"]
        DBStore["SQLiteStore (WAL Persistence: data/runtime/teaching_tool.db)"]
    end

    LecturerUI --> Router
    StudentClassUI --> Router
    StudentHomeUI --> Router
    Router --> AuthMgr
    Router --> NetGuard
    NetGuard --> AttendSvc
    Router --> RosterSvc
    Router --> HeadcountSvc
    Router --> EngageSvc
    Router --> LLMSvc
    Router --> DBStore
    AttendSvc --> RosterSvc
    AttendSvc --> HeadcountSvc
    AttendSvc --> QREnc
```

### Component Responsibilities

| Component | Module | Primary Responsibility |
|---|---|---|
| **1. `SessionManager` & `UserSession`** | `app/auth.py` | Issues cryptographically random opaque session tokens (`secrets.token_urlsafe(32)`) stored in `HttpOnly; SameSite=Lax` cookies and accepted via `Authorization: Bearer`. Enforces server-authoritative RBAC (`401`/`403`), exclusive `LECTURER_PASSCODE` override (disabling built-in demo codes), and decouples user login from official course roster membership. |
| **2. `NetworkGuard`** | `app/network_guard.py` | Inspects the real socket peer IP (`request.remote_ip`) against the classroom Mobile Hotspot subnet (`192.168.137.0/24`) and configured classroom LAN ranges. Enforces Hotspot-only access strictly on `/api/attendance/checkin` while keeping Homework Review, Lecture Summaries, and Offline Q&A accessible from home. |
| **3. `RosterService`** | `app/roster_service.py` | Dynamically parses uploaded `CSV` and pure-Python Office Open XML `.xlsx` student rosters for any course, keyed strictly by unique `student_id` (preventing same-name collisions). |
| **4. `HeadcountService`** | `app/headcount_service.py` | Runs genuine pre-trained **OpenCV Zoo YuNet ONNX** (`app/models_cv/face_detection_yunet_2023mar.onnx`) convolutional face detection off the Tornado event loop (`ThreadPoolExecutor`) with full-frame + overlapping `2x2` tiled multi-scale inference and NMS. Returns `0` on blank/synthetic negative controls and clusters real faces into front-to-back rows with collar-level pins. |
| **5. `AttendanceService`** | `app/attendance_service.py` | Manages the lecturer-controlled open/close gate, mandatory QR `session_id` + `session_token` binding, official roster membership verification, `409 Conflict` photo-replacement reset guard (preventing orphaned seat claims), privacy-preserving student state projections (`get_student_session_state`), explicit seat selection, `0`-headcount safety guards, collision detection, and UTF-8 BOM `CSV` export. |
| **6. `EngagementService`** | `app/engagement_service.py` | Manages real-time and offline Q&A comments (named or anonymous, `0` initial likes, toggleable single like per user, author/lecturer edit & delete, pinning, official lecturer replies) and in-app KISS polls (duplicate-option validation, vote switching/cancellation, lock/reopen, reset, delete). |
| **7. `LLMService`** | `app/llm_service.py` | Runs asynchronously off the Tornado `IOLoop` (`ThreadPoolExecutor`) to provide input-grounded lecture summarization (`TF-Salience NLP` + `Gemini 2.5 Flash` text & multimodal `.mp4/.webm/.mp3/.wav`) and genuine GitHub repository code review (strict URL validation/canonicalization, parallel GitHub REST API + raw file fetching, Python `ast.parse` + multi-language code metrics, optional Gemini critique, and cohort benchmarking). |
| **8. `QREncoder`** | `app/qr_encoder.py` | Pure-Python **ISO/IEC 18004** standards-compliant QR Code encoder with GF(256) Reed-Solomon error correction, generating crisp smartphone-scannable SVGs. |
| **9. `SQLiteStore`** | `app/storage.py` | Persists roster, attendance sessions, photo blobs, check-ins, comments, polls, summaries, and homework reviews in `data/runtime/teaching_tool.db` (WAL mode) across server restarts. |

---

## 2. Low-Level UML Class Diagram (To-Do #8)

The following UML Class Diagram defines all domain entities, authentication/persistence helpers, and service classes implemented in `app/`:

```mermaid
classDiagram
    class UserSession {
        +str token
        +str first_name
        +str last_name
        +str full_name
        +str email
        +str role
        +str student_id
    }

    class SessionManager {
        -Dict~str,UserSession~ _sessions
        +create_session(...) UserSession
        +get_session(token: str) Optional~UserSession~
        +revoke_session(token: str) bool
    }

    class StudentRecord {
        +str student_id
        +str name
        +str group
        +str email
    }

    class BoundingBox {
        +int box_id
        +int x1
        +int y1
        +int x2
        +int y2
        +float confidence
        +str row_label
    }

    class AttendanceCheckIn {
        +str student_name
        +str student_id
        +str timestamp
        +str client_ip
        +bool network_verified
        +Optional~int~ claimed_box_id
        +str student_email
    }

    class ValidationReport {
        +int roster_count
        +int reported_count
        +int photo_headcount
        +bool is_count_matched
        +List~str~ seat_collisions
        +int unverified_ip_attempts
        +str status
    }

    class CommentItem {
        +str comment_id
        +str author
        +str author_email
        +str text
        +bool is_anonymous
        +str mode
        +Set~str~ upvoters
        +bool resolved
        +bool pinned
        +bool edited
        +str lecturer_reply
    }

    class Poll {
        +str poll_id
        +str question
        +List~str~ options
        +Dict~str,int~ votes
        +Set~str~ voters
        +Dict~str,str~ voter_choices
        +bool is_active
    }

    class LectureSummary {
        +str summary_id
        +str title
        +str overview
        +List~str~ key_concepts
        +List~str~ questions_raised
        +List~str~ action_items
        +str engine_used
    }

    class RepoReviewResult {
        +str repo_url
        +str student_name
        +int oop_score
        +int docs_score
        +int tests_score
        +int overall_score
        +List~str~ files_inspected
        +str analysis_engine
        +List~str~ strengths
        +List~str~ improvements
    }

    class NetworkGuard {
        -List~IPv4Network~ allowed_subnets
        +is_classroom_network(client_ip: str) bool
        +verify_attendance_access(client_ip: str, network_mode: str) bool
    }

    class RosterService {
        -str course_name
        -Dict~str,StudentRecord~ _students
        +load_from_csv_text(csv_text: str, course_name: str) List~StudentRecord~
        +load_from_xlsx_bytes(xlsx_bytes: bytes, course_name: str) List~StudentRecord~
        +find_student(student_id: str, email: str, name: str) Optional~StudentRecord~
        +add_student(name: str, student_id: str, group: str, email: str) StudentRecord
        +remove_student(identifier: str) Optional~StudentRecord~
        +get_roster() List~StudentRecord~
    }

    class HeadcountService {
        -Path model_path
        -str model_name
        -float score_threshold
        +detect_and_annotate(image_bytes: bytes) Tuple~int, List~BoundingBox~, bytes~
    }

    class AttendanceService {
        -RosterService roster_service
        -NetworkGuard network_guard
        -str session_id
        -str session_token
        -bool is_open
        -Dict~str,AttendanceCheckIn~ check_ins
        -Optional~int~ photo_headcount
        -List~BoundingBox~ detected_boxes
        +start_session(course_name: str, base_url: str) Dict
        +reset_for_new_roster() None
        +record_photo_headcount(count: int, boxes: List~BoundingBox~, auto_open: bool) Dict
        +check_in(student_name: str, client_ip: str, claimed_box_id: Optional~int~, session_id: str, session_token: str) AttendanceCheckIn
        +get_student_session_state(student_name: str, student_email: str, student_id: str) Dict
        +cross_validate() ValidationReport
        +export_csv() str
    }

    class EngagementService {
        -Dict~str,CommentItem~ _comments
        -Dict~str,Poll~ _polls
        +add_comment(author: str, text: str, is_anonymous: bool, mode: str) CommentItem
        +upvote_comment(comment_id: str, voter_key: str, toggle: bool) CommentItem
        +edit_comment(comment_id: str, new_text: str, requester_email: str, requester_role: str) CommentItem
        +delete_comment(comment_id: str, requester_email: str, requester_role: str) bool
        +create_poll(question: str, options: List~str~) Poll
        +vote_poll(poll_id: str, option: Optional~str~, voter_key: str) Poll
    }

    class LLMService {
        -str api_key
        -str github_token
        +canonicalize_github_url(repo_url: str) Tuple~str, str, str~
        +summarize_transcript(title: str, transcript_text: str) LectureSummary
        +summarize_media(title: str, media_bytes: bytes, mime_type: str) LectureSummary
        +review_repository(repo_url: str, student_name: str) RepoReviewResult
        +compare_repositories() Dict
    }

    class SQLiteStore {
        -Path db_path
        +has_persisted_state() bool
        +save_context(ctx) None
        +load_context(ctx) bool
    }

    SessionManager --> UserSession : manages
    AttendanceService --> RosterService : queries by student_id
    AttendanceService --> NetworkGuard : validates Hotspot IP
    AttendanceService --> AttendanceCheckIn : manages
    AttendanceService --> ValidationReport : produces
    AttendanceService --> BoundingBox : tracks claims
    HeadcountService --> BoundingBox : produces via YuNet
    RosterService --> StudentRecord : manages
    EngagementService --> CommentItem : manages
    EngagementService --> Poll : manages
    LLMService --> LectureSummary : generates
    LLMService --> RepoReviewResult : generates
```

---

## 3. Sequence Diagrams (To-Do #8)

### 3.1 Sequence Diagram 1: Authenticated Hotspot Attendance, YuNet Headcount & Collision Check (Feature 1)

```mermaid
sequenceDiagram
    actor Lecturer
    actor StudentInClass as Student (In Class on Hotspot)
    actor StudentRemote as Student (At Home / Cafeteria)
    participant API as Tornado Controller (app/main.py)
    participant Auth as SessionManager
    participant Guard as NetworkGuard
    participant HeadSvc as HeadcountService (YuNet)
    participant AttSvc as AttendanceService
    participant DB as SQLiteStore

    Lecturer->>API: POST /api/auth/login (passcode="1234")
    API->>Auth: create_session(role="lecturer")
    Auth-->>Lecturer: Set-Cookie HttpOnly + session_token

    Lecturer->>API: POST /api/roster/upload (CSV or .xlsx)
    API->>AttSvc: RosterService.load() & reset_for_new_roster()
    API->>DB: save_context()

    Lecturer->>API: POST /api/attendance/photo (photo, expected_session_id)
    API->>HeadSvc: await run_in_executor(detect_and_annotate)
    HeadSvc-->>API: count=N (0 if blank), boxes=[#1..#N]
    API->>AttSvc: Verify session_id unchanged (else 409) & record_photo_headcount(N, boxes)
    API->>DB: save_context()
    API-->>Lecturer: Cached Photo URL + ISO/IEC 18004 QR (session_id + session_token)

    StudentInClass->>API: GET /api/attendance/photo_image?v=1 (ETag cached)
    API-->>StudentInClass: 200 OK (JPEG) or 304 Not Modified

    StudentInClass->>API: POST /api/attendance/checkin (claimed_box=#5, session_id, session_token)
    API->>Auth: require_auth() -> UserSession (student_id)
    API->>Guard: verify_attendance_access(request.remote_ip="192.168.137.42")
    Guard-->>API: True (Verified Classroom Hotspot)
    API->>AttSvc: check_in(student_id, box=#5, session_id, session_token)
    AttSvc->>AttSvc: cross_validate() (N_reported vs N_counted & collisions)
    API->>DB: save_context()
    AttSvc-->>StudentInClass: 200 OK (Privacy-scoped student state)

    StudentRemote->>API: POST /api/attendance/checkin (IP="84.108.xx.xx")
    API->>Guard: verify_attendance_access("84.108.xx.xx")
    Guard-->>API: NetworkAccessError
    API-->>StudentRemote: 403 Forbidden (Must connect to Lecturer Hotspot)

    Lecturer->>API: GET /api/attendance/export
    API->>AttSvc: export_csv()
    AttSvc-->>Lecturer: Download UTF-8 BOM Spreadsheet (.csv)
```

### 3.2 Sequence Diagram 2: Live/Offline Q&A (`+1` Toggle) & In-App KISS Polls (Features 2 & 3)

```mermaid
sequenceDiagram
    actor Student
    actor Lecturer
    participant API as Tornado Controller
    participant Engage as EngagementService
    participant DB as SQLiteStore

    Student->>API: POST /api/comments (text, is_anonymous=True)
    API->>Engage: add_comment() -> upvotes=0
    API->>DB: save_context()
    Student->>API: POST /api/comments/upvote (comment_id)
    API->>Engage: upvote_comment(comment_id, session.email, toggle=True)
    API->>DB: save_context()
    Engage-->>Lecturer: Sorted Q&A Feed (Pinned -> Unresolved -> Highest +1)

    Lecturer->>API: POST /api/polls (question, unique options)
    API->>Engage: create_poll() (rejects duplicate options with 400)
    API->>DB: save_context()
    Student->>API: POST /api/polls/vote (poll_id, option)
    API->>Engage: vote_poll(poll_id, option, session.email, allow_toggle_or_change=True)
    API->>DB: save_context()
    Engage-->>Lecturer: Live Percentage Bars Updated
```

### 3.3 Sequence Diagram 3: Honest Lecture Summary & Real GitHub Code Review (Features 4 & 5)

```mermaid
sequenceDiagram
    actor RemoteStudent as Student (At Home)
    actor Lecturer
    participant API as Tornado Controller
    participant LLMSvc as LLMService
    participant GH as GitHub REST API
    participant DB as SQLiteStore

    Note over RemoteStudent,API: Accessible from Home (No Hotspot Required)
    RemoteStudent->>API: POST /api/homework/review (repo_url)
    API->>LLMSvc: canonicalize_github_url(repo_url)
    LLMSvc->>GH: GET /repos/{owner}/{repo} & /git/trees/{branch}?recursive=1
    GH-->>LLMSvc: Real tree paths + raw README / source / test files
    LLMSvc->>LLMSvc: ast.parse() classes, functions, tests + optional Gemini critique
    API->>DB: save_context()
    LLMSvc-->>RemoteStudent: Evidence-Backed Scores + files_inspected + Peer Comparison

    Lecturer->>API: POST /api/video/summarize (transcript_text or multipart .mp4/.mp3)
    API->>LLMSvc: summarize_transcript() or summarize_media()
    API->>DB: save_context()
    LLMSvc-->>Lecturer: Input-Grounded Structured Summary + Honest engine_used
```
