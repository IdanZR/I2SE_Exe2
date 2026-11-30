"""LLMService — Honest Input-Grounded Lecture Summarizer (Feature 4) & Real GitHub Code Reviewer (Feature 5)."""

from __future__ import annotations

import ast
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import uuid

import requests

from app.models import LectureSummary, RepoReviewResult


ROOT_DIR = Path(__file__).resolve().parent.parent

# Stopwords for TF-salience extractive summarization (Hebrew & English)
STOPWORDS = {
    # English
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have",
    "has", "had", "not", "but", "you", "your", "can", "will", "about", "into", "their",
    "they", "them", "our", "out", "all", "one", "two", "more", "when", "what", "which",
    "who", "how", "why", "where", "there", "here", "then", "than", "also", "just",
    "very", "some", "any", "each", "been", "being", "does", "did", "doing", "its",
    "his", "her", "she", "him", "we", "us", "my", "me", "in", "on", "at", "to", "of",
    "by", "as", "is", "it", "be", "or", "an", "so", "if", "no", "up", "do",
    # Hebrew
    "של", "את", "על", "עם", "לא", "גם", "כי", "אם", "או", "זה", "זו", "זאת", "הוא",
    "היא", "הם", "הן", "אני", "אנחנו", "אתה", "אתם", "אבל", "רק", "כל", "כמו", "בין",
    "אחרי", "לפני", "תוך", "כדי", "אשר", "שלא", "יש", "אין", "היה", "היו", "להיות",
    "עוד", "יותר", "מאוד", "כאן", "שם", "אז", "מה", "מי", "איך", "למה", "מדוע", "מתי",
    "איפה", "כך", "לכן", "אלא", "אך", "מן", "אל", "עד", "ליד", "דרך", "נגד", "בעד",
    "בו", "בה", "בם", "לה", "לו", "להם", "שלו", "שלה", "שלהם", "שלנו", "הזה", "הזאת",
}

ALLOWED_MEDIA_MIMES = {
    "video/mp4",
    "video/webm",
    "video/quicktime",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/mp4",
    "audio/x-m4a",
    "audio/m4a",
    "audio/ogg",
}

GITHUB_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class LLMService:
    """
    Provides real, verifiable intelligence for:
    - Feature 4: Input-grounded lecture summarization from transcripts (.txt/.vtt/.srt)
      or recorded audio/video (.mp4/.webm/.mp3/.wav via Gemini multimodal API).
    - Feature 5: Real GitHub repository inspection via GitHub REST API + static AST
      code analysis (+ optional Gemini code critique) and cohort benchmarking.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        github_token: Optional[str] = None,
        github_fetcher: Optional[Callable[[str, str], Dict[str, Any]]] = None,
        seed_demo: bool = True,
    ) -> None:
        self.api_key = (api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")).strip()
        self.github_token = (
            github_token if github_token is not None else os.environ.get("GITHUB_TOKEN", "")
        ).strip()
        self._github_fetcher = github_fetcher
        self._lock = threading.RLock()
        self._summaries: List[LectureSummary] = []
        # Keyed by lowercase canonical URL (https://github.com/owner/repo)
        self._reviews: Dict[str, RepoReviewResult] = {}
        if seed_demo:
            self._seed_demo_data()

    def _seed_demo_data(self) -> None:
        """
        Seed initial workspace with honest, real artifacts:
        1. One summary generated from the real sample Zoom transcript file.
        2. One real static-AST inspection of THIS actual repository on disk (no fabricated metrics).
        """
        sample_transcript_path = ROOT_DIR / "data" / "sample_zoom_transcript.txt"
        if sample_transcript_path.exists():
            default_transcript = sample_transcript_path.read_text(encoding="utf-8")
        else:
            default_transcript = (
                "00:02:10 Lecturer: Today we design a modular KISS web-based teaching tool "
                "covering attendance verification, classroom Q&A, live polls, lecture summaries, and homework code review.\n"
                "00:15:20 Student Question: How do we prevent students outside the classroom from spoofing QR attendance?\n"
                "00:16:05 Lecturer: Enforce classroom Hotspot subnet checks on the attendance endpoint and cross-validate against real CV headcount.\n"
                "00:32:40 Lecturer: Make sure every component in the architecture diagram has unit and integration tests before submission."
            )
        self.summarize_transcript(
            title="הרצאה 4 — תכנון ארכיטקטורת כלי ההוראה ואימות נוכחות (תמלול לדוגמה)",
            transcript_text=default_transcript,
        )

        # Honest local AST scan of THIS project as initial baseline (0 network calls on startup)
        try:
            local_payload = self._inspect_local_directory(ROOT_DIR)
            if local_payload["tree_paths"]:
                self._review_from_payload(
                    canonical_url="https://github.com/IdanZR/I2SE_Exe2",
                    owner="IdanZR",
                    repo="I2SE_Exe2",
                    student_name="פרויקט הקורס (סריקת מאגר נוכחי)",
                    payload=local_payload,
                    submitted_by_email="",
                    engine_label="Local Workspace Snapshot + Static AST Code Analyzer",
                )
        except Exception:
            pass

    # ==================================================================
    # Feature 4: Honest Input-Grounded Lecture Summarizer (Text + Media)
    # ==================================================================

    @staticmethod
    def _clean_transcript_lines(transcript_text: str) -> List[str]:
        """Strip SRT/VTT cue headers and timestamps while preserving spoken content."""
        cleaned: List[str] = []
        for raw_line in (transcript_text or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.upper() == "WEBVTT":
                continue
            # Skip SRT sequence index numbers and timestamp arrow lines
            if line.isdigit():
                continue
            if "-->" in line and re.search(r"\d{1,2}:\d{2}", line):
                continue
            # Remove leading timestamps like "00:05:12" or "[05:12]"
            line = re.sub(r"^\[?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\]?\s*[-–:]?\s*", "", line).strip()
            if line:
                cleaned.append(line)
        return cleaned

    @staticmethod
    def _split_sentences(lines: List[str]) -> List[str]:
        sentences: List[str] = []
        for line in lines:
            parts = re.split(r"(?<=[.!?])\s+", line)
            for p in parts:
                s = p.strip()
                if len(s) >= 8:
                    sentences.append(s)
        if not sentences and lines:
            return lines
        return sentences

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        tokens = re.findall(r"[A-Za-z0-9\u0590-\u05ff]{2,}", text.lower())
        return [t for t in tokens if t not in STOPWORDS and not t.isdigit()]

    def _extractive_summarize(
        self, title: str, transcript_text: str, engine_used: str
    ) -> LectureSummary:
        """
        Purely input-grounded extractive summarizer (TF-salience + sentence ranking).
        NEVER injects hardcoded domain sentences unrelated to the uploaded transcript.
        """
        lines = self._clean_transcript_lines(transcript_text)
        if not lines:
            raise ValueError("התמלול אינו מכיל טקסט תקין לאחר ניקוי חותמות זמן.")

        sentences = self._split_sentences(lines)
        all_tokens = self._tokenize(" ".join(sentences))
        word_counts = Counter(all_tokens)
        total_words = len(re.findall(r"[A-Za-z0-9\u0590-\u05ff]+", " ".join(sentences)))

        # Score each sentence strictly by term frequency salience of words in THIS transcript
        scored: List[Tuple[float, int, str]] = []
        for idx, sent in enumerate(sentences):
            toks = self._tokenize(sent)
            if not toks:
                score = 0.0
            else:
                unique_toks = set(toks)
                score = sum(word_counts[t] for t in unique_toks) / (len(unique_toks) ** 0.5)
                # Slight boost for opening context sentences
                if idx == 0:
                    score *= 1.12
            scored.append((score, idx, sent))

        # Overview: top 2-3 most informative sentences from the actual transcript, in chronological order
        top_overview_items = sorted(
            sorted(scored, key=lambda x: x[0], reverse=True)[: min(3, len(scored))],
            key=lambda x: x[1],
        )
        overview_body = " ".join(item[2] for item in top_overview_items)
        if len(overview_body) > 520:
            overview_body = overview_body[:517].rstrip() + "..."
        overview = (
            f"סיכום מבוסס-תמלול עבור '{title}' ({len(sentences)} משפטים, {total_words} מילים): "
            f"{overview_body}"
        )

        # Key concepts: top distinct salient terms + most representative sentences containing them
        top_terms = [term for term, _ in word_counts.most_common(12)]
        key_concepts: List[str] = []
        used_sent_idxs: set[int] = set()
        if top_terms:
            key_concepts.append(f"מונחים מרכזיים שזוהו בתמלול: {', '.join(top_terms[:7])}")

        for _, idx, sent in sorted(scored, key=lambda x: x[0], reverse=True):
            if idx in used_sent_idxs:
                continue
            if "?" in sent:
                continue
            key_concepts.append(sent)
            used_sent_idxs.add(idx)
            if len(key_concepts) >= 5:
                break

        # Questions raised: strictly extracted from actual transcript
        questions: List[str] = []
        q_markers = ("question", "שאלה", "שואל", "שואלת", "?")
        for sent in sentences:
            low = sent.lower()
            if "?" in sent or any(m in low for m in q_markers):
                if sent not in questions:
                    questions.append(sent)
            if len(questions) >= 5:
                break
        if not questions:
            questions = ["לא זוהו שאלות מפורשות בתמלול זה."]

        # Action items: strictly extracted from actual transcript
        action_items: List[str] = []
        a_markers = (
            "deadline", "todo", "to-do", "submit", "homework", "assignment",
            "exercise", "exam", "read ", "prepare ", "next week", "due ",
            "מטלה", "תרגיל", "הגשה", "להגיש", "לקרוא", "להכין", "משימה",
            "מבחן", "תאריך יעד", "שיעור הבא", "חובה",
        )
        for sent in sentences:
            low = sent.lower()
            if any(m in low for m in a_markers):
                if sent not in action_items:
                    action_items.append(sent)
            if len(action_items) >= 5:
                break
        if not action_items:
            action_items = ["לא זוהו משימות הגשה או מטלות מפורשות בתמלול זה."]

        return LectureSummary(
            summary_id="SUM-" + uuid.uuid4().hex[:6].upper(),
            title=title,
            overview=overview,
            key_concepts=key_concepts[:5],
            questions_raised=questions[:5],
            action_items=action_items[:5],
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
            engine_used=engine_used,
        )

    def summarize_transcript(
        self,
        title: str,
        transcript_text: str,
    ) -> LectureSummary:
        """
        Generate a structured pedagogical summary grounded strictly in the provided transcript.
        Uses Gemini 2.5 Flash API when GEMINI_API_KEY is configured and reachable;
        otherwise falls back honestly to the local TF-salience extractive summarizer.
        """
        clean_title = (title or "").strip() or "סיכום הרצאה מוקלטת (Recorded Class Session)"
        clean_text = (transcript_text or "").strip()
        if not clean_text:
            raise ValueError("תמלול ההרצאה אינו יכול להיות ריק.")

        gemini_attempted = False
        if self.api_key:
            gemini_attempted = True
            gemini_summary = self._call_gemini_for_summary(clean_title, clean_text)
            if gemini_summary is not None:
                with self._lock:
                    self._summaries.insert(0, gemini_summary)
                return gemini_summary

        engine_label = (
            "Local Extractive Summarizer (Gemini API unavailable — fallback)"
            if gemini_attempted
            else "Local Extractive Summarizer (TF-Salience NLP)"
        )
        summary = self._extractive_summarize(clean_title, clean_text, engine_used=engine_label)
        with self._lock:
            self._summaries.insert(0, summary)
        return summary

    def summarize_media(
        self,
        title: str,
        media_bytes: bytes,
        mime_type: str,
        filename: str = "",
    ) -> LectureSummary:
        """
        Transcribe and summarize an uploaded classroom video/audio recording (.mp4/.webm/.mp3/.wav)
        using Gemini 2.5 Flash multimodal API.
        Never fabricates a fake summary when GEMINI_API_KEY is missing or unreachable.
        """
        clean_title = (title or "").strip() or (filename or "הקלטת הרצאה (וידאו / אודיו)")
        if not media_bytes:
            raise ValueError("קובץ המדיה שהועלה ריק.")

        norm_mime = (mime_type or "").split(";")[0].strip().lower()
        if not norm_mime or norm_mime == "application/octet-stream":
            ext = Path(filename or "").suffix.lower()
            ext_map = {
                ".mp4": "video/mp4",
                ".webm": "video/webm",
                ".mov": "video/quicktime",
                ".mp3": "audio/mpeg",
                ".wav": "audio/wav",
                ".m4a": "audio/mp4",
                ".ogg": "audio/ogg",
            }
            norm_mime = ext_map.get(ext, "")

        if norm_mime not in ALLOWED_MEDIA_MIMES:
            raise ValueError(
                f"פורמט מדיה לא נתמך ({norm_mime or filename}). "
                "יש להעלות וידאו/אודיו (.mp4, .webm, .mp3, .wav, .m4a) או קובץ תמלול (.txt, .vtt, .srt)."
            )

        max_bytes = 20 * 1024 * 1024
        if len(media_bytes) > max_bytes:
            raise ValueError("קובץ הווידאו/אודיו גדול מ-20MB. מומלץ להעלות הקלטת אודיו דחוסה או קובץ כתוביות (.vtt/.srt).")

        if not self.api_key:
            raise ValueError(
                "תמלול וסיכום אוטומטי ישיר מקובץ וידאו/אודיו דורש הגדרת GEMINI_API_KEY בשרת. "
                "ללא מפתח API ניתן להעלות קובץ כתוביות/תמלול (.vtt / .srt / .txt) מהקלטת Zoom או Meet."
            )

        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash:generateContent?key={self.api_key}"
        )
        prompt = (
            "Transcribe and summarize this university lecture recording strictly based on what is spoken. "
            "Do NOT invent topics not mentioned in the recording. Return valid JSON in Hebrew with keys: "
            "overview (string), key_concepts (list of strings), questions_raised (list of strings), "
            f"action_items (list of strings).\nLecture title: {clean_title}"
        )
        encoded = base64.b64encode(media_bytes).decode("ascii")
        try:
            resp = requests.post(
                url,
                json={
                    "contents": [
                        {
                            "parts": [
                                {"text": prompt},
                                {"inline_data": {"mime_type": norm_mime, "data": encoded}},
                            ]
                        }
                    ],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=60,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Gemini API returned HTTP {resp.status_code}")
            raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(raw_text)
        except Exception as exc:
            raise RuntimeError(f"עיבוד המדיה מול Gemini API נכשל: {exc}") from exc

        summary = LectureSummary(
            summary_id="SUM-" + uuid.uuid4().hex[:6].upper(),
            title=clean_title,
            overview=str(parsed.get("overview", "")).strip() or "הסיכום הופק מהקלטת השיעור.",
            key_concepts=[str(x) for x in parsed.get("key_concepts", [])][:6],
            questions_raised=[str(x) for x in parsed.get("questions_raised", [])][:6]
            or ["לא זוהו שאלות מפורשות בהקלטה."],
            action_items=[str(x) for x in parsed.get("action_items", [])][:6]
            or ["לא זוהו משימות מפורשות בהקלטה."],
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
            engine_used="Gemini 2.5 Flash Multimodal (Audio/Video)",
        )
        with self._lock:
            self._summaries.insert(0, summary)
        return summary

    def list_summaries(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [s.to_dict() for s in self._summaries]

    def edit_summary(
        self,
        summary_id: str,
        title: Optional[str] = None,
        overview: Optional[str] = None,
        key_concepts: Optional[List[str]] = None,
        action_items: Optional[List[str]] = None,
    ) -> LectureSummary:
        """Allow lecturer to edit and refine a lecture summary."""
        for s in self._summaries:
            if s.summary_id == summary_id:
                if title is not None and title.strip():
                    s.title = title.strip()
                if overview is not None and overview.strip():
                    s.overview = overview.strip()
                if key_concepts is not None:
                    s.key_concepts = [c.strip() for c in key_concepts if c and c.strip()]
                if action_items is not None:
                    s.action_items = [a.strip() for a in action_items if a and a.strip()]
                return s
        raise KeyError(f"Summary '{summary_id}' not found.")

    def delete_summary(self, summary_id: str) -> bool:
        """Delete a lecture summary by ID (Lecturer only)."""
        before = len(self._summaries)
        self._summaries = [s for s in self._summaries if s.summary_id != summary_id]
        if len(self._summaries) == before:
            raise KeyError(f"Summary '{summary_id}' not found.")
        return True

    # ==================================================================
    # Feature 5: Real GitHub Repository Code Inspection & Benchmarking
    # ==================================================================

    @staticmethod
    def canonicalize_github_url(repo_url: str) -> Tuple[str, str, str]:
        """
        Strictly validate and canonicalize a GitHub repository URL.
        - Rejects invalid URLs (e.g. 'not-a-github-url', non-github hosts, missing repo segment).
        - Strips trailing slashes and '.git' suffix so identical repos never create duplicates
          or receive different scores.
        Returns (canonical_display_url, owner, repo).
        """
        raw = (repo_url or "").strip()
        if not raw:
            raise ValueError("כתובת מאגר GitHub היא שדה חובה.")
        if raw.lower().startswith("github.com/") or raw.lower().startswith("www.github.com/"):
            raw = "https://" + raw

        parsed = urlparse(raw)
        if parsed.scheme not in ("http", "https"):
            raise ValueError(
                f"כתובת מאגר לא תקינה ('{repo_url}'). יש להזין קישור GitHub מלא בפורמט https://github.com/owner/repo."
            )
        host = (parsed.netloc or "").lower()
        if host not in ("github.com", "www.github.com"):
            raise ValueError(
                f"הדומיין '{host}' אינו GitHub. יש להזין קישור בפורמט https://github.com/owner/repo."
            )

        segments = [seg for seg in parsed.path.split("/") if seg]
        if len(segments) < 2:
            raise ValueError(
                f"קישור GitHub חסר שם משתמש או שם מאגר ('{repo_url}'). הפורמט הנדרש: https://github.com/owner/repo."
            )
        owner = segments[0]
        repo = segments[1]
        if repo.endswith(".git"):
            repo = repo[:-4]
        if not owner or not repo or not GITHUB_SEGMENT_RE.match(owner) or not GITHUB_SEGMENT_RE.match(repo):
            raise ValueError(f"שם המשתמש או המאגר ב-GitHub אינם תקינים: '{owner}/{repo}'.")

        canonical_display = f"https://github.com/{owner}/{repo}"
        return canonical_display, owner, repo

    def _github_headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "Ariel-SmartClass-Ex2-Reviewer",
        }
        if self.github_token:
            headers["Authorization"] = f"Bearer {self.github_token}"
        return headers

    def _fetch_github_repo_payload(self, owner: str, repo: str) -> Dict[str, Any]:
        """
        Fetch real repository metadata, recursive file tree, and key source/doc/test file contents
        directly from GitHub REST API + raw.githubusercontent.com using connection pooling
        and concurrent parallel downloads (eliminating 17s+ sequential latency).
        """
        if self._github_fetcher is not None:
            return self._github_fetcher(owner, repo)

        headers = self._github_headers()
        repo_api = f"https://api.github.com/repos/{owner}/{repo}"
        with requests.Session() as http:
            http.headers.update(headers)
            try:
                r_meta = http.get(repo_api, timeout=8)
            except requests.RequestException as exc:
                raise ValueError(f"לא ניתן להתחבר ל-GitHub API עבור '{owner}/{repo}': {exc}") from exc

            if r_meta.status_code == 404:
                raise ValueError(f"המאגר '{owner}/{repo}' לא נמצא ב-GitHub (404) או שהוא פרטי.")
            if r_meta.status_code == 403:
                raise ValueError("הגעת למגבלת הקריאות של GitHub API (403 Rate Limit). הגדר GITHUB_TOKEN או נסה שוב מאוחר יותר.")
            if r_meta.status_code != 200:
                raise ValueError(f"שגיאה בקריאת המאגר מ-GitHub (HTTP {r_meta.status_code}).")

            meta_json = r_meta.json()
            default_branch = meta_json.get("default_branch") or "main"
            description = meta_json.get("description") or ""
            primary_language = meta_json.get("language") or "Unknown"

            tree_api = f"https://api.github.com/repos/{owner}/{repo}/git/trees/{default_branch}?recursive=1"
            tree_paths: List[str] = []
            try:
                r_tree = http.get(tree_api, timeout=8)
                if r_tree.status_code == 200:
                    tree_paths = [
                        item["path"]
                        for item in r_tree.json().get("tree", [])
                        if item.get("type") == "blob" and item.get("path")
                    ]
            except requests.RequestException:
                tree_paths = []

            selected_paths = self._select_files_to_inspect(tree_paths)
            raw_headers = {"User-Agent": headers["User-Agent"]}

            def _download_raw(rel_path: str) -> Tuple[str, Optional[str]]:
                raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{default_branch}/{rel_path}"
                try:
                    resp = http.get(raw_url, headers=raw_headers, timeout=6)
                    if resp.status_code == 200:
                        return rel_path, resp.text[:40000]
                except requests.RequestException:
                    pass
                return rel_path, None

            fetched_map: Dict[str, str] = {}
            if selected_paths:
                workers = min(6, len(selected_paths))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for rel_path, text in pool.map(_download_raw, selected_paths):
                        if text is not None:
                            fetched_map[rel_path] = text

            # Preserve deterministic inspection order matching selected_paths
            file_contents = {p: fetched_map[p] for p in selected_paths if p in fetched_map}

        return {
            "default_branch": default_branch,
            "description": description,
            "language": primary_language,
            "tree_paths": tree_paths,
            "file_contents": file_contents,
        }

    @staticmethod
    def _select_files_to_inspect(tree_paths: List[str]) -> List[str]:
        """Choose README, planning docs, core source files, and test files for real static inspection."""
        readmes: List[str] = []
        docs: List[str] = []
        tests: List[str] = []
        sources: List[str] = []

        code_exts = (".py", ".js", ".ts", ".java", ".cpp", ".cc", ".cs", ".go")
        for p in tree_paths:
            low = p.lower()
            name = low.rsplit("/", 1)[-1]
            if any(skip in low for skip in ("node_modules/", ".git/", "venv/", "__pycache__/", "dist/", "build/")):
                continue
            if name.startswith("readme"):
                readmes.append(p)
            elif low.endswith((".md", ".txt", ".rst")):
                docs.append(p)
            elif low.endswith(code_exts) and ("test" in low or "spec" in low):
                tests.append(p)
            elif low.endswith(code_exts):
                sources.append(p)

        selected: List[str] = []
        selected.extend(readmes[:2])
        selected.extend(docs[:3])
        selected.extend(sources[:5])
        selected.extend(tests[:3])
        # Deduplicate while preserving order
        seen = set()
        out: List[str] = []
        for p in selected:
            if p not in seen:
                seen.add(p)
                out.append(p)
        return out[:12]

    @classmethod
    def _inspect_local_directory(cls, base_dir: Path) -> Dict[str, Any]:
        """Read actual files from a local project directory using the exact same analyzer pipeline."""
        tree_paths: List[str] = []
        for p in sorted(base_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(base_dir).as_posix()
            low = rel.lower()
            if any(
                part in low
                for part in ("__pycache__/", ".git/", "data/runtime/", ".venv/", "venv/", "node_modules/")
            ):
                continue
            tree_paths.append(rel)

        selected = cls._select_files_to_inspect(tree_paths)
        file_contents: Dict[str, str] = {}
        for rel in selected:
            try:
                file_contents[rel] = (base_dir / rel).read_text(encoding="utf-8", errors="ignore")[:40000]
            except Exception:
                continue

        return {
            "default_branch": "main",
            "description": "Local workspace snapshot",
            "language": "Python",
            "tree_paths": tree_paths,
            "file_contents": file_contents,
        }

    @staticmethod
    def _analyze_repo_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Perform real static inspection over actual repository tree paths and downloaded file text:
        - Python AST parsing for classes, methods/functions, docstrings, and test_* functions.
        - Multi-language regex parsing for JS/TS/Java/C++/C#/Go files.
        - Real doc/README/Mermaid diagram detection.
        """
        tree_paths: List[str] = list(payload.get("tree_paths") or [])
        file_contents: Dict[str, str] = dict(payload.get("file_contents") or {})
        low_paths = [p.lower() for p in tree_paths]

        readme_files = [p for p in tree_paths if p.lower().rsplit("/", 1)[-1].startswith("readme")]
        doc_files = [p for p in tree_paths if p.lower().endswith(".md") and p not in readme_files]
        code_exts = (".py", ".js", ".ts", ".java", ".cpp", ".cc", ".cs", ".go")
        test_files = [
            p for p in tree_paths
            if p.lower().endswith(code_exts) and ("test" in p.lower() or "spec" in p.lower())
        ]
        source_files = [
            p for p in tree_paths
            if p.lower().endswith(code_exts) and p not in test_files
        ]

        has_readme = len(readme_files) > 0
        has_srs = any("srs" in p for p in low_paths)
        has_sow = any("sow" in p for p in low_paths)
        has_arch_doc = any("arch" in p or "design" in p or "uml" in p for p in low_paths)
        has_tests = len(test_files) > 0

        readme_words = 0
        has_diagrams = False
        class_names: List[str] = []
        functions_count = 0
        test_cases_count = 0
        docstrings_count = 0

        for path, content in file_contents.items():
            low = path.lower()
            if low.rsplit("/", 1)[-1].startswith("readme"):
                readme_words += len(re.findall(r"[A-Za-z0-9\u0590-\u05ff]+", content))
            if low.endswith(".md"):
                if "```mermaid" in low or "```mermaid" in content.lower() or "classdiagram" in content.lower() or "sequencediagram" in content.lower():
                    has_diagrams = True
                if "srs" in content.lower() and "software requirements" in content.lower():
                    has_srs = True
                if "statement of work" in content.lower():
                    has_sow = True
            elif low.endswith(".py"):
                try:
                    tree = ast.parse(content)
                    for node in ast.walk(tree):
                        if isinstance(node, ast.ClassDef):
                            class_names.append(node.name)
                            if ast.get_docstring(node):
                                docstrings_count += 1
                        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            functions_count += 1
                            if node.name.startswith("test_"):
                                test_cases_count += 1
                            if ast.get_docstring(node):
                                docstrings_count += 1
                except SyntaxError:
                    # Fallback regex if a student Python file has a syntax error
                    class_names.extend(re.findall(r"^\s*class\s+([A-Za-z_]\w*)", content, flags=re.MULTILINE))
                    test_cases_count += len(re.findall(r"^\s*def\s+(test_\w+)", content, flags=re.MULTILINE))
            elif low.endswith((".js", ".ts", ".java", ".cpp", ".cc", ".cs")):
                class_names.extend(re.findall(r"\bclass\s+([A-Za-z_]\w*)", content))
                functions_count += len(re.findall(r"\bfunction\s+[A-Za-z_]\w*", content))
                test_cases_count += len(re.findall(r"\b(?:it|test)\s*\(|@Test\b", content))

        # Deduplicate class names preserving order
        unique_classes: List[str] = []
        for cn in class_names:
            if cn not in unique_classes:
                unique_classes.append(cn)

        return {
            "total_files": len(tree_paths),
            "files_inspected": list(file_contents.keys()),
            "has_readme": has_readme,
            "readme_words": readme_words,
            "doc_files": doc_files,
            "has_srs": has_srs,
            "has_sow": has_sow,
            "has_arch_doc": has_arch_doc,
            "has_diagrams": has_diagrams,
            "source_files_count": len(source_files),
            "test_files_count": len(test_files),
            "has_tests": has_tests,
            "classes_count": len(unique_classes),
            "class_names": unique_classes[:12],
            "functions_count": functions_count,
            "test_cases_count": test_cases_count,
            "docstrings_count": docstrings_count,
            "language": payload.get("language") or "Unknown",
            "default_branch": payload.get("default_branch") or "main",
        }

    def _review_from_payload(
        self,
        canonical_url: str,
        owner: str,
        repo: str,
        student_name: str,
        payload: Dict[str, Any],
        submitted_by_email: str,
        engine_label: str,
    ) -> RepoReviewResult:
        metrics = self._analyze_repo_payload(payload)
        files_inspected: List[str] = metrics["files_inspected"]

        # Transparent, assignment-agnostic rubric (0..100) evaluating ONLY real code quality,
        # documentation/writing quality, and testing — never tied to a specific course assignment!
        # 1. Code Quality & Modularity (0..100, stored in oop_score)
        oop_score = 25 if metrics["source_files_count"] > 0 else 15
        oop_score += min(25, metrics["source_files_count"] * 7)
        oop_score += min(25, metrics["classes_count"] * 5 + metrics["functions_count"] * 2)
        oop_score += min(15, metrics["docstrings_count"] * 3)
        if metrics["has_arch_doc"] or metrics["has_diagrams"]:
            oop_score += 10
        oop_score = min(100, oop_score)

        # 2. Documentation & Written Text Quality (0..100, stored in docs_score)
        docs_score = 15
        if metrics["has_readme"]:
            docs_score += 30 + min(25, metrics["readme_words"] // 20)
        docs_score += min(18, len(metrics["doc_files"]) * 9)
        docs_score += min(12, metrics["docstrings_count"] * 2)
        docs_score = min(100, docs_score)

        # 3. Testing & Reliability (0..100)
        tests_score = 10
        if metrics["has_tests"]:
            tests_score += 25
            tests_score += min(25, metrics["test_files_count"] * 5)
            tests_score += min(40, metrics["test_cases_count"] * 3)
        tests_score = min(100, tests_score)

        overall_score = int(round(0.45 * oop_score + 0.30 * docs_score + 0.25 * tests_score))

        # Evidence-based strengths & improvements grounded purely in code & text quality
        strengths: List[str] = []
        improvements: List[str] = []

        if metrics["has_readme"] and metrics["readme_words"] >= 60:
            strengths.append(f"קיים קובץ README מפורט וברור ({metrics['readme_words']} מילים שנקראו בפועל).")
        elif metrics["has_readme"]:
            improvements.append(
                f"קובץ ה-README קצר ({metrics['readme_words']} מילים) — מומלץ להרחיב הסבר על המבנה, אופן ההרצה ודוגמאות שימוש."
            )
        else:
            improvements.append("חסר קובץ README.md בשורש המאגר להסבר על הפרויקט, מטרתו והוראות ההרצה.")

        if metrics["classes_count"] > 0 or metrics["functions_count"] > 0:
            sample_cls = f" (כולל: {', '.join(metrics['class_names'][:5])})" if metrics["class_names"] else ""
            strengths.append(
                f"מבנה קוד מודולרי: זוהו {metrics['source_files_count']} קובצי קוד, "
                f"{metrics['classes_count']} מחלקות ו-{metrics['functions_count']} פונקציות{sample_cls}."
            )
        else:
            improvements.append("לא זוהה קוד מקור מובנה בקבצים שנסרקו — מומלץ לפרק את הלוגיקה לפונקציות ומודולים קריאים.")

        if metrics["docstrings_count"] >= 3:
            strengths.append(f"תיעוד פנימי טוב בקוד ({metrics['docstrings_count']} docstrings שזוהו בקבצים שנקראו).")
        elif metrics["source_files_count"] > 0:
            improvements.append("מומלץ להוסיף הערות/docstrings קצרות וברורות לפונקציות ולמחלקות המרכזיות לשיפור הקריאות.")

        if metrics["has_tests"]:
            strengths.append(
                f"נמצאו {metrics['test_files_count']} קובצי בדיקות עם {metrics['test_cases_count']} בדיקות אוטומטיות שנסרקו."
            )
        else:
            improvements.append("לא נמצאו בדיקות אוטומטיות במאגר — מומלץ להוסיף בדיקות יחידה (Unit Tests) למניעת תקלות.")

        if len(metrics["doc_files"]) > 0:
            strengths.append(f"קיימים {len(metrics['doc_files'])} קובצי תיעוד ומלל נוספים במאגר.")

        if not strengths:
            strengths.append(f"נסרקו {metrics['total_files']} קבצים במאגר (שפה עיקרית: {metrics['language']}).")
        if not improvements:
            improvements.append("איכות הקוד, בהירות התיעוד והבדיקות במאגר ברמה גבוהה ועקבית.")

        final_engine = engine_label
        summary_text = (
            f"סקירת איכות קוד ומלל עבור '{student_name}' ({canonical_url}, ענף {metrics['default_branch']}): "
            f"נקראו {len(files_inspected)} קבצים מתוך {metrics['total_files']} קבצים במאגר "
            f"({metrics['source_files_count']} קובצי קוד, {metrics['test_files_count']} קובצי בדיקות, "
            f"{metrics['classes_count']} מחלקות, {metrics['functions_count']} פונקציות, {metrics['test_cases_count']} בדיקות). "
            f"ציון משוקלל: {overall_score}/100 (איכות קוד: {oop_score}, תיעוד ומלל: {docs_score}, בדיקות: {tests_score})."
        )

        # Optional Gemini LLM qualitative review grounded strictly in the real files fetched
        if self.api_key and files_inspected and "Local Workspace Snapshot" not in engine_label:
            self._last_gemini_error = ""
            llm_notes = self._call_gemini_for_repo_review(
                canonical_url=canonical_url,
                metrics=metrics,
                file_contents=payload.get("file_contents") or {},
            )
            if llm_notes is not None:
                final_engine = "GitHub REST API + Static AST + Gemini 2.5 Flash"
                if llm_notes.get("summary"):
                    summary_text = str(llm_notes["summary"]).strip()
                if llm_notes.get("strengths"):
                    strengths = [str(x) for x in llm_notes["strengths"]][:5]
                if llm_notes.get("improvements"):
                    improvements = [str(x) for x in llm_notes["improvements"]][:5]
            else:
                reason = getattr(self, "_last_gemini_error", "")
                detail = f" ({reason})" if reason else ""
                final_engine = f"GitHub REST API + Static AST Analyzer (Gemini unavailable — fallback{detail})"

        arch_notes = (
            f"Branch: {metrics['default_branch']} | Language: {metrics['language']} | "
            f"Total files: {metrics['total_files']} | Files inspected: {len(files_inspected)} | "
            f"Classes: {metrics['classes_count']} | Tests: {metrics['test_cases_count']}"
        )

        result = RepoReviewResult(
            repo_url=canonical_url,
            student_name=student_name,
            oop_score=oop_score,
            docs_score=docs_score,
            tests_score=tests_score,
            overall_score=overall_score,
            strengths=strengths,
            improvements=improvements,
            summary=summary_text,
            architecture_notes=arch_notes,
            submitted_by_email=(submitted_by_email or "").strip().lower(),
            files_inspected=files_inspected,
            analysis_engine=final_engine,
        )
        with self._lock:
            self._reviews[canonical_url.lower()] = result
        return result

    def review_repository(
        self,
        repo_url: str,
        student_name: str = "",
        metadata: Optional[Dict[str, Any]] = None,
        submitted_by_email: str = "",
    ) -> RepoReviewResult:
        """
        Validate a GitHub URL, canonicalize it (preventing trailing-slash duplicates),
        fetch real files via GitHub REST API (or supplied real payload), and run static AST
        + optional Gemini review.
        """
        canonical_url, owner, repo = self.canonicalize_github_url(repo_url)
        inferred_name = (student_name or "").strip() or owner

        if metadata and "tree_paths" in metadata:
            payload = metadata
            engine_label = "Provided Repository Payload + Static AST Code Analyzer"
        else:
            payload = self._fetch_github_repo_payload(owner, repo)
            engine_label = "GitHub REST API + Static AST Code Analyzer"

        return self._review_from_payload(
            canonical_url=canonical_url,
            owner=owner,
            repo=repo,
            student_name=inferred_name,
            payload=payload,
            submitted_by_email=submitted_by_email,
            engine_label=engine_label,
        )

    def delete_review(
        self,
        repo_url: str,
        requester_email: str = "",
        requester_role: str = "student",
    ) -> bool:
        """Delete a repository review (allowed for Lecturer or the student who submitted it)."""
        try:
            canonical_url, _, _ = self.canonicalize_github_url(repo_url)
            key = canonical_url.lower()
        except ValueError:
            key = (repo_url or "").strip().lower()

        if key not in self._reviews:
            raise KeyError(f"Repository review '{repo_url}' not found.")
        rec = self._reviews[key]
        clean_req = (requester_email or "").strip().lower()
        is_owner = bool(clean_req and clean_req == (rec.submitted_by_email or "").strip().lower())
        is_lecturer = (requester_role or "").strip().lower() == "lecturer"
        if not (is_owner or is_lecturer):
            raise PermissionError("אין הרשאה למחוק מאגר של סטודנט אחר.")
        del self._reviews[key]
        return True

    def batch_review_csv(self, csv_text: str, submitted_by_email: str = "") -> List[RepoReviewResult]:
        """Batch-analyze a CSV list of real student GitHub assignment repositories."""
        cleaned = (csv_text or "").lstrip("\ufeff").strip()
        if not cleaned:
            raise ValueError("קובץ רשימת המאגרים ריק.")
        reader = csv.reader(io.StringIO(cleaned))
        rows = [[c.strip() for c in r] for r in reader if any(c.strip() for c in r)]
        if not rows:
            raise ValueError("לא נמצאו שורות תקינות בקובץ.")

        results: List[RepoReviewResult] = []
        errors: List[str] = []
        for idx, row in enumerate(rows):
            if idx == 0 and any("repo" in c.lower() or "url" in c.lower() or "student" in c.lower() for c in row):
                continue
            if len(row) >= 2 and ("github.com" in row[1].lower() or row[1].lower().startswith("http")):
                name, url = row[0], row[1]
            elif "github.com" in row[0].lower() or row[0].lower().startswith("http"):
                name, url = "", row[0]
            else:
                continue
            try:
                results.append(
                    self.review_repository(
                        repo_url=url,
                        student_name=name,
                        submitted_by_email=submitted_by_email,
                    )
                )
            except Exception as exc:
                errors.append(f"{url}: {exc}")

        if not results:
            detail = f" ({'; '.join(errors[:2])})" if errors else ""
            raise ValueError(f"לא נמצאו מאגרי GitHub תקינים שניתן היה לסרוק בקובץ.{detail}")
        return results

    def compare_repositories(
        self,
        reviews: Optional[List[RepoReviewResult]] = None,
        viewer_email: str = "",
        viewer_role: str = "student",
    ) -> Dict[str, Any]:
        """Compare multiple inspected student homework repositories side-by-side."""
        with self._lock:
            items = reviews if reviews is not None else list(self._reviews.values())
        if not items:
            return {
                "count": 0,
                "class_averages": {"overall": 0, "oop": 0, "docs": 0, "tests": 0},
                "ranked_reviews": [],
                "comparison_insights": "טרם הוזנו מאגרי מטלות להשוואה.",
            }

        ranked = sorted(items, key=lambda r: r.overall_score, reverse=True)
        n = len(ranked)
        avg_overall = round(sum(r.overall_score for r in ranked) / n, 1)
        avg_oop = round(sum(r.oop_score for r in ranked) / n, 1)
        avg_docs = round(sum(r.docs_score for r in ranked) / n, 1)
        avg_tests = round(sum(r.tests_score for r in ranked) / n, 1)

        top = ranked[0]
        insight = (
            f"השוואה כיתתית בין {n} מאגרים מאומתים: הציון הממוצע הוא {avg_overall}/100 "
            f"(איכות קוד: {avg_oop}, תיעוד ומלל: {avg_docs}, בדיקות: {avg_tests}). "
            f"ההגשה המובילה היא של '{top.student_name}' ({top.overall_score}/100)."
        )

        return {
            "count": n,
            "class_averages": {
                "overall": avg_overall,
                "oop": avg_oop,
                "docs": avg_docs,
                "tests": avg_tests,
            },
            "ranked_reviews": [
                r.to_dict(viewer_email=viewer_email, viewer_role=viewer_role) for r in ranked
            ],
            "comparison_insights": insight,
        }

    def export_comparison_csv(self) -> str:
        """Export the ranked homework review cohort table as an Excel-compatible UTF-8 BOM CSV."""
        comp = self.compare_repositories()
        output = io.StringIO()
        output.write("\ufeff")
        writer = csv.writer(output)
        writer.writerow([
            "Rank",
            "Student / Team",
            "GitHub Repo URL",
            "OOP Score",
            "Docs Score",
            "Tests Score",
            "Overall Score",
            "Files Inspected",
            "Analysis Engine",
            "Strengths",
            "Improvements",
        ])
        for idx, r in enumerate(comp["ranked_reviews"], start=1):
            writer.writerow([
                idx,
                r["student_name"],
                r["repo_url"],
                r["oop_score"],
                r["docs_score"],
                r["tests_score"],
                r["overall_score"],
                "; ".join(r.get("files_inspected") or []),
                r.get("analysis_engine") or "",
                " | ".join(r["strengths"]),
                " | ".join(r["improvements"]),
            ])
        return output.getvalue()

    def _call_gemini_for_summary(self, title: str, transcript_text: str) -> Optional[LectureSummary]:
        """Call Gemini 2.5 Flash REST API when GEMINI_API_KEY is present."""
        try:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"gemini-2.5-flash:generateContent?key={self.api_key}"
            )
            prompt = (
                "Summarize the following university lecture transcript STRICTLY from the text provided. "
                "Do NOT invent any topics, technologies, or deadlines that are not explicitly in the transcript. "
                "Return valid JSON in Hebrew with keys: overview (string), key_concepts (list of strings), "
                "questions_raised (list of strings), action_items (list of strings).\n"
                f"Title: {title}\nTranscript:\n{transcript_text[:8000]}"
            )
            resp = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "thinkingConfig": {"thinkingBudget": 0},
                    },
                },
                timeout=25,
            )
            if resp.status_code == 200:
                raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if raw_text.startswith("```"):
                    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
                parsed = json.loads(raw_text)
                overview = str(parsed.get("overview", "")).strip()
                if not overview:
                    return None
                return LectureSummary(
                    summary_id="SUM-" + uuid.uuid4().hex[:6].upper(),
                    title=title,
                    overview=overview,
                    key_concepts=[str(x) for x in parsed.get("key_concepts", [])][:6],
                    questions_raised=[str(x) for x in parsed.get("questions_raised", [])][:6]
                    or ["לא זוהו שאלות מפורשות בתמלול זה."],
                    action_items=[str(x) for x in parsed.get("action_items", [])][:6]
                    or ["לא זוהו משימות מפורשות בתמלול זה."],
                    created_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
                    engine_used="Gemini 2.5 Flash API",
                )
        except Exception:
            pass
        return None

    def _call_gemini_for_repo_review(
        self,
        canonical_url: str,
        metrics: Dict[str, Any],
        file_contents: Dict[str, str],
    ) -> Optional[Dict[str, Any]]:
        """Generate grounded Hebrew code-review critique using Gemini 2.5 Flash over real fetched files."""
        try:
            excerpts = []
            for path, content in list(file_contents.items())[:6]:
                excerpts.append(f"--- FILE: {path} ---\n{content[:1400]}")
            joined = "\n\n".join(excerpts)

            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"gemini-2.5-flash:generateContent?key={self.api_key}"
            )
            prompt = (
                "You are an objective, general-purpose code and writing quality reviewer evaluating a GitHub repository. "
                "Do NOT judge the repository against any specific course assignment or template "
                "(do NOT ask for SRS, SoW, Mermaid diagrams, or specific app features unless the repository itself is about them). "
                "Evaluate ONLY the actual quality of the code and written text/documentation present in the repository: "
                "code readability, modularity, naming, error handling, maintainability, test quality, and clarity/structure of the README and written prose. "
                "Cite ONLY real files, functions, classes, and text shown below. "
                "Return valid JSON in Hebrew with keys: "
                "summary (string), strengths (list of 2-4 concise strings), improvements (list of 2-4 concise actionable strings).\n"
                f"Repository: {canonical_url}\n"
                f"Primary language: {metrics['language']} | "
                f"Measured metrics: source_files={metrics['source_files_count']}, classes={metrics['classes_count']}, "
                f"functions={metrics['functions_count']}, docstrings={metrics['docstrings_count']}, "
                f"test_files={metrics['test_files_count']}, tests={metrics['test_cases_count']}, "
                f"has_readme={metrics['has_readme']} ({metrics['readme_words']} words), extra_doc_files={len(metrics['doc_files'])}\n"
                f"Inspected excerpts:\n{joined[:8000]}"
            )
            resp = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "thinkingConfig": {"thinkingBudget": 0},
                    },
                },
                timeout=25,
            )
            if resp.status_code == 200:
                raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if raw_text.startswith("```"):
                    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
                parsed = json.loads(raw_text)
                if isinstance(parsed, dict) and parsed.get("summary"):
                    return parsed
                self._last_gemini_error = "invalid JSON payload"
            else:
                try:
                    err_msg = resp.json().get("error", {}).get("message", "")[:90]
                except Exception:
                    err_msg = ""
                self._last_gemini_error = f"HTTP {resp.status_code}" + (f": {err_msg}" if err_msg else "")
        except Exception as exc:
            self._last_gemini_error = type(exc).__name__
        return None
