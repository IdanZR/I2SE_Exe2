# Software Architecture, Components, Class & Sequence Diagrams (To-Do #7 & #8)

This document specifies the high-level software components (To-Do #7) and the low-level UML Class Diagrams and Sequence Diagrams (To-Do #8) for the KISS Web-Based Teaching Tool.

---

## 1. Main Software Components (To-Do #7)

The system follows a clean **Layered Service-Oriented Architecture** separating the responsive Web UI, the HTTP API Controller layer (`FastAPI`), and six decoupled domain services:

```mermaid
flowchart TD
    subgraph Client_Layer["Client Layer (Zero-Install Web Browsers)"]
        LecturerUI["Lecturer Dashboard UI (Laptop / Projector)"]
        StudentClassUI["In-Class Student Mobile UI (Connected via Hotspot)"]
        StudentHomeUI["Remote Student UI (Connected from Home)"]
    end

    subgraph API_Layer["API & Access Control Layer (FastAPI)"]
        Router["REST API Controller (app/main.py)"]
        NetGuard["NetworkGuard (Hotspot Subnet Verifier)"]
    end

    subgraph Service_Layer["Core Domain Services"]
        RosterSvc["RosterService (Dynamic CSV/Excel Roster)"]
        AttendSvc["AttendanceService (QR, Check-In, Cross-Validator, CSV Export)"]
        HeadcountSvc["HeadcountService (CV / YOLO Student Detection & Box Numbering)"]
        EngageSvc["EngagementService (Live/Offline Q&A +1 Upvotes & KISS Polls)"]
        LLMSvc["LLMService & HomeworkReviewService (Video Summary & Repo Comparison)"]
    end

    LecturerUI --> Router
    StudentClassUI --> Router
    StudentHomeUI --> Router
    Router --> NetGuard
    NetGuard --> AttendSvc
    Router --> RosterSvc
    Router --> HeadcountSvc
    Router --> EngageSvc
    Router --> LLMSvc
    AttendSvc --> RosterSvc
    AttendSvc --> HeadcountSvc
```

### Component Responsibilities

| Component | Module | Primary Responsibility |
|---|---|---|
| **1. `NetworkGuard`** | `app/network_guard.py` | Inspects client IP (`X-Forwarded-For` / socket peer IP) against the classroom Mobile Hotspot subnet (`192.168.137.0/24`) and configured classroom LAN ranges. Enforces Hotspot-only access for attendance check-in while keeping offline features open from home. |
| **2. `RosterService`** | `app/roster_service.py` | Dynamically parses uploaded `CSV`/`XLSX` student lists for any course (not hardcoded to a fixed class), normalizes student records, and supports on-the-fly student additions. |
| **3. `HeadcountService`** | `app/headcount_service.py` | Runs Computer Vision detection (YOLOv8 / multi-scale person & head detector) on an uploaded classroom photograph, counts students ($N_{\text{counted}}$), and draws numbered bounding boxes (`#1 .. #N`) onto the image. |
| **4. `AttendanceService`** | `app/attendance_service.py` | Manages the active attendance session, QR token generation, student self-report check-ins, interactive seat box (`#k`) claims, cross-validation between $N_{\text{reported}}$ and $N_{\text{counted}}$, seat collision detection, and Excel-compatible UTF-8 BOM `CSV` export. |
| **5. `EngagementService`** | `app/engagement_service.py` | Manages real-time and offline student comments/suggestions (named or anonymous, 0 initial likes, toggleable single like per user, author/lecturer edit & delete, pinning, lecturer replies) and instant in-app KISS polls (vote, switch, cancel, lock/reopen, reset, delete). |
| **6. `LLMService` & `HomeworkReviewService`** | `app/llm_service.py` | Interfaces with Gemini LLM (with a deterministic local analyzer fallback) to generate, edit, and delete structured summaries of recorded class transcripts (`Feature 4`) and deep architectural reviews, CSV batch analysis, export, and cross-student comparisons of GitHub homework repositories (`Feature 5`). |
| **7. `QREncoder`** | `app/qr_encoder.py` | Pure-Python **ISO/IEC 18004** standards-compliant QR Code encoder with GF(256) Reed-Solomon error correction, generating crisp smartphone-scannable SVGs for the active LAN/Hotspot session URL. |

---

## 2. Low-Level UML Class Diagram (To-Do #8)

The following UML Class Diagram defines all domain entities and service classes implemented in `app/`:

```mermaid
classDiagram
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
    }

    class AttendanceCheckIn {
        +str student_name
        +str student_id
        +str timestamp
        +str client_ip
        +bool network_verified
        +Optional~int~ claimed_box_id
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
        +str text
        +bool is_anonymous
        +str mode
        +int upvotes
        +bool resolved
        +str created_at
    }

    class Poll {
        +str poll_id
        +str question
        +List~str~ options
        +Dict~str,int~ votes
        +Set~str~ voters
        +bool is_active
    }

    class LectureSummary {
        +str summary_id
        +str title
        +str overview
        +List~str~ key_concepts
        +List~str~ questions_raised
        +List~str~ action_items
        +str created_at
    }

    class RepoReviewResult {
        +str repo_url
        +str student_name
        +int oop_score
        +int docs_score
        +int tests_score
        +int overall_score
        +List~str~ strengths
        +List~str~ improvements
        +str summary
    }

    class NetworkGuard {
        -List~IPv4Network~ allowed_subnets
        +is_classroom_network(client_ip: str) bool
        +verify_attendance_access(client_ip: str, network_mode: str) bool
    }

    class RosterService {
        -str course_name
        -Dict~str,StudentRecord~ students
        +load_from_csv_text(csv_text: str, course_name: str) List~StudentRecord~
        +add_student(name: str, student_id: str, group: str) StudentRecord
        +get_roster() List~StudentRecord~
    }

    class HeadcountService {
        -str model_name
        +detect_and_annotate(image_bytes: bytes) Tuple~int, List~BoundingBox~, bytes~
    }

    class AttendanceService {
        -RosterService roster_service
        -NetworkGuard network_guard
        -str session_token
        -Dict~str,AttendanceCheckIn~ check_ins
        -int photo_headcount
        -List~BoundingBox~ detected_boxes
        +start_session(course_name: str, base_url: str) Dict
        +record_photo_headcount(count: int, boxes: List~BoundingBox~, annotated_b64: str) Dict
        +check_in(student_name: str, client_ip: str, claimed_box_id: Optional~int~, network_mode: str) AttendanceCheckIn
        +cross_validate() ValidationReport
        +export_csv() str
    }

    class EngagementService {
        -Dict~str,CommentItem~ comments
        -Dict~str,Poll~ polls
        +add_comment(author: str, text: str, is_anonymous: bool, mode: str) CommentItem
        +upvote_comment(comment_id: str, voter_key: str) CommentItem
        +resolve_comment(comment_id: str) CommentItem
        +create_poll(question: str, options: List~str~) Poll
        +vote_poll(poll_id: str, option: str, voter_key: str) Poll
    }

    class LLMService {
        -Optional~str~ api_key
        +summarize_transcript(title: str, transcript_text: str) LectureSummary
        +review_repository(repo_url: str, student_name: str, metadata: Dict) RepoReviewResult
        +compare_repositories(reviews: List~RepoReviewResult~) Dict
    }

    AttendanceService --> RosterService : queries dynamic roster
    AttendanceService --> NetworkGuard : validates Hotspot IP
    AttendanceService --> AttendanceCheckIn : manages
    AttendanceService --> ValidationReport : produces
    AttendanceService --> BoundingBox : tracks claims
    HeadcountService --> BoundingBox : produces
    RosterService --> StudentRecord : manages
    EngagementService --> CommentItem : manages
    EngagementService --> Poll : manages
    LLMService --> LectureSummary : generates
    LLMService --> RepoReviewResult : generates
```

---

## 3. Sequence Diagrams (To-Do #8)

### 3.1 Sequence Diagram 1: Hotspot-Gated Attendance, AI Photo Headcount & Cross-Validation (Feature 1)

```mermaid
sequenceDiagram
    actor Lecturer
    actor StudentInClass as Student (In Class on Hotspot)
    actor StudentRemote as Student (At Home / Cafeteria)
    participant API as FastAPI Controller
    participant Guard as NetworkGuard
    participant HeadSvc as HeadcountService
    participant AttSvc as AttendanceService

    Lecturer->>API: POST /api/roster/upload (Dynamic CSV)
    API->>AttSvc: RosterService.load_from_csv_text()
    Lecturer->>API: POST /api/attendance/start
    API->>AttSvc: start_session() -> QR Code & Token
    Lecturer->>API: POST /api/attendance/photo (Upload Class Photo)
    API->>HeadSvc: detect_and_annotate(image_bytes)
    HeadSvc-->>API: count=N, boxes=[#1..#N], annotated_img
    API->>AttSvc: record_photo_headcount(N, boxes)
    API-->>Lecturer: Display Annotated Photo (#1..#N) & QR Code

    StudentInClass->>API: POST /api/attendance/checkin (name, claimed_box=#5, IP=192.168.137.42)
    API->>Guard: is_classroom_network("192.168.137.42")
    Guard-->>API: True (Verified Classroom Hotspot)
    API->>AttSvc: check_in(name, IP, box=#5, verified=True)
    AttSvc->>AttSvc: cross_validate() (Compare reported vs N & check box collisions)
    AttSvc-->>StudentInClass: 200 OK (Attendance Verified at Seat #5)

    StudentRemote->>API: POST /api/attendance/checkin (name, claimed_box=#8, IP=84.108.xx.xx)
    API->>Guard: is_classroom_network("84.108.xx.xx")
    Guard-->>API: False (External Network Blocked)
    API-->>StudentRemote: 403 Forbidden (Must connect to Lecturer Hotspot)

    Lecturer->>API: GET /api/attendance/export
    API->>AttSvc: export_csv()
    AttSvc-->>Lecturer: Download Verified Attendance Spreadsheet (.csv)
```

### 3.2 Sequence Diagram 2: Live/Offline Comments (`+1` Upvotes) & On-the-Spot KISS Polls (Features 2 & 3)

```mermaid
sequenceDiagram
    actor Student
    actor Lecturer
    participant API as FastAPI Controller
    participant Engage as EngagementService

    Student->>API: POST /api/comments (text, is_anonymous=True, mode="live")
    API->>Engage: add_comment()
    Engage-->>API: CommentItem (upvotes=1)
    Student->>API: POST /api/comments/{id}/upvote
    API->>Engage: upvote_comment(id, voter_key)
    Engage-->>Lecturer: Sorted Q&A Feed (Highest +1 at top)

    Lecturer->>API: POST /api/polls (question, options)
    API->>Engage: create_poll()
    Engage-->>Student: Active Poll rendered inside Student Web App
    Student->>API: POST /api/polls/{id}/vote (option="Clear")
    API->>Engage: vote_poll(id, option, voter_key)
    Engage-->>Lecturer: Real-time Bar Chart updated
```

### 3.3 Sequence Diagram 3: Remote Homework Deep Review & Video Summarization (Features 4 & 5)

```mermaid
sequenceDiagram
    actor RemoteStudent as Student (At Home)
    actor Lecturer
    participant API as FastAPI Controller
    participant LLMSvc as LLMService

    Note over RemoteStudent,API: Accessible from Home (No Hotspot Required)
    RemoteStudent->>API: POST /api/homework/compare (repo_urls=[...])
    API->>LLMSvc: review_repository() for each repo
    LLMSvc->>LLMSvc: Fetch README/code metadata & run LLM evaluation
    LLMSvc->>LLMSvc: compare_repositories(reviews)
    LLMSvc-->>RemoteStudent: Deep Review Scores + Peer Comparison Table

    Lecturer->>API: POST /api/video/summarize (transcript_text)
    API->>LLMSvc: summarize_transcript(title, transcript_text)
    LLMSvc-->>Lecturer: Structured Summary (Concepts, Q&A, Action Items)
```
