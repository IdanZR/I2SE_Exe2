// I2SE Ex2 — KISS Web-Based Teaching Tool Client Logic

let currentAppState = null;
let currentRole = "lecturer"; // "lecturer" | "student_hotspot" | "student_remote"
let voterDeviceKey = "DEV-" + Math.random().toString(36).substring(2, 9).toUpperCase();

document.addEventListener("DOMContentLoaded", () => {
    refreshState();
});

function showToast(message, type = "success") {
    const box = document.getElementById("toastBox");
    box.textContent = message;
    box.className = `toast ${type}`;
    setTimeout(() => {
        box.className = "toast hidden";
    }, 5500);
}

function switchTab(tabId) {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-tab") === tabId);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.id === tabId);
    });
}

function setAppRole(role) {
    currentRole = role;
    document.getElementById("modeLecturerBtn").classList.toggle("active", role === "lecturer");
    document.getElementById("modeStudentHotspotBtn").classList.toggle("active", role === "student_hotspot");
    document.getElementById("modeStudentRemoteBtn").classList.toggle("active", role === "student_remote");

    const banner = document.getElementById("networkBanner");
    const bannerText = document.getElementById("networkBannerText");
    const netBadge = document.getElementById("studentNetBadge");
    const remoteAlert = document.getElementById("remoteLockNotice");

    if (role === "lecturer") {
        banner.className = "network-banner hotspot";
        bannerText.textContent =
            "🟢 מצב מרצה (מקרן / לפטופ — מארח Hotspot: 192.168.137.1) — שליטה מלאה על נוכחות, סקרים, סיכום וידאו והשוואת מטלות.";
        netBadge.className = "badge badge-success";
        netBadge.textContent = "מחובר ל-Hotspot הכיתתי (192.168.137.x)";
        remoteAlert.classList.add("hidden");
    } else if (role === "student_hotspot") {
        banner.className = "network-banner hotspot";
        bannerText.textContent =
            "📱 מצב סטודנט בכיתה (מחובר ל-Hotspot של המרצה: 192.168.137.42) — סימון נוכחות ותיוג בתמונה מאושרים!";
        netBadge.className = "badge badge-success";
        netBadge.textContent = "🟢 מאומת Hotspot כיתתי (192.168.137.42)";
        remoteAlert.classList.add("hidden");
    } else {
        banner.className = "network-banner remote";
        bannerText.textContent =
            "🏠 מצב סטודנט בבית / קפיטריה (רשת חיצונית: 84.108.22.91) — דיווח נוכחות נעול ע\"י NetworkGuard, אך השוואת מטלות, סיכום שיעור והערות אופליין פתוחים!";
        netBadge.className = "badge badge-danger";
        netBadge.textContent = "🔒 רשת חיצונית — בית / קפיטריה (84.108.22.91)";
        remoteAlert.classList.remove("hidden");
    }
}

async function refreshState() {
    try {
        const res = await fetch("/api/state");
        const data = await res.json();
        currentAppState = data;
        renderAttendance(data.attendance);
        renderComments(data.comments);
        renderPolls(data.active_poll);
        renderSummaries(data.summaries);
        renderHomework(data.homework_comparison);
    } catch (err) {
        console.error("Failed to fetch state:", err);
    }
}

// =====================================================================
// FEATURE 1: ATTENDANCE, INTERACTIVE PHOTO CLICK & DYNAMIC ROSTER
// =====================================================================

function renderAttendance(att) {
    if (!att) return;
    document.getElementById("statCourseName").textContent = att.course_name;
    document.getElementById("statRosterCount").textContent = att.roster.length;
    document.getElementById("statReportedCount").textContent = att.validation.reported_count;
    document.getElementById("statBlockedCount").textContent = att.validation.unverified_ip_attempts;
    document.getElementById("statPhotoCount").textContent =
        att.photo_headcount !== null ? att.photo_headcount : 0;
    document.getElementById("statMaxBox").textContent =
        att.photo_headcount !== null ? att.photo_headcount : 0;

    const valCard = document.getElementById("validationCard");
    document.getElementById("statValidationStatus").textContent = att.validation.status;
    document.getElementById("statValidationDetails").textContent = att.validation.details;
    if (att.validation.is_count_matched) {
        valCard.className = "stat-card validation-card verified";
    } else if (att.validation.seat_collisions.length > 0 || att.validation.reported_count > (att.photo_headcount || 0)) {
        valCard.className = "stat-card validation-card alert";
    } else {
        valCard.className = "stat-card validation-card";
    }

    document.getElementById("sessionIdText").textContent = att.session_id;
    document.getElementById("hotspotUrlText").textContent = att.qr_url;
    document.getElementById("qrSvgContainer").innerHTML = att.qr_svg;

    const photoImg = document.getElementById("classroomPhotoImg");
    if (att.annotated_photo_b64 && photoImg.src !== att.annotated_photo_b64) {
        photoImg.src = att.annotated_photo_b64;
    }

    // Populate student selector dropdown preserving current selection
    const select = document.getElementById("studentSelect");
    const prevValue = select.value;
    select.innerHTML = "";
    const checkedInMap = {};
    att.check_ins.forEach((c) => {
        checkedInMap[c.student_name] = c;
    });

    att.roster.forEach((st, idx) => {
        const opt = document.createElement("option");
        opt.value = st.name;
        const chk = checkedInMap[st.name];
        opt.textContent = chk
            ? `✅ ${st.name} (${st.group}) — סומן בתיבה #${chk.claimed_box_id || "-"}`
            : `${idx + 1}. ${st.name} (${st.group})`;
        select.appendChild(opt);
    });
    if (prevValue && Array.from(select.options).some((o) => o.value === prevValue)) {
        select.value = prevValue;
    }

    // Count seat box claims for collision highlighting
    const boxClaimCounts = {};
    att.check_ins.forEach((c) => {
        if (c.claimed_box_id) {
            boxClaimCounts[c.claimed_box_id] = (boxClaimCounts[c.claimed_box_id] || 0) + 1;
        }
    });

    // Render Attendance Roster Table
    const tbody = document.getElementById("attendanceTableBody");
    tbody.innerHTML = "";
    att.roster.forEach((st) => {
        const chk = checkedInMap[st.name];
        const tr = document.createElement("tr");
        let statusBadge = `<span class="badge badge-warning">טרם סרק</span>`;
        let boxText = "-";
        let ipText = "-";

        if (chk) {
            const hasCollision = chk.claimed_box_id && boxClaimCounts[chk.claimed_box_id] > 1;
            if (hasCollision) {
                statusBadge = `<span class="badge badge-danger">⚠️ התנגשות מושב #${chk.claimed_box_id}</span>`;
            } else {
                statusBadge = `<span class="badge badge-success">נוכח מאומת ✓</span>`;
            }
            boxText = chk.claimed_box_id ? `<strong>#${chk.claimed_box_id}</strong>` : "-";
            ipText = `<code>${chk.client_ip}</code>`;
        }

        tr.innerHTML = `
            <td>${st.student_id}</td>
            <td><strong>${st.name}</strong></td>
            <td>${st.group}</td>
            <td>${statusBadge}</td>
            <td>${boxText}</td>
            <td>${ipText}</td>
        `;
        tbody.appendChild(tr);
    });
}

function handlePhotoClick(event) {
    if (!currentAppState || !currentAppState.attendance) return;
    const boxes = currentAppState.attendance.detected_boxes || [];
    if (!boxes.length) return;

    const img = event.currentTarget;
    const rect = img.getBoundingClientRect();
    const clickX = event.clientX - rect.left;
    const clickY = event.clientY - rect.top;

    const scaleX = (img.naturalWidth || 2000) / rect.width;
    const scaleY = (img.naturalHeight || 1500) / rect.height;
    const realX = clickX * scaleX;
    const realY = clickY * scaleY;

    // Find matching or closest bounding box (#1..#N)
    let matchedBox = null;
    for (const b of boxes) {
        if (realX >= b.x1 && realX <= b.x2 && realY >= b.y1 && realY <= b.y2) {
            matchedBox = b;
            break;
        }
    }
    if (!matchedBox) {
        let minDist = Infinity;
        for (const b of boxes) {
            const cx = (b.x1 + b.x2) / 2;
            const cy = (b.y1 + b.y2) / 2;
            const dist = Math.hypot(realX - cx, realY - cy);
            if (dist < minDist) {
                minDist = dist;
                matchedBox = b;
            }
        }
    }

    if (matchedBox) {
        document.getElementById("seatBoxInput").value = matchedBox.box_id;
        document.getElementById("selectedBoxBanner").innerHTML =
            `🎯 בחרת בתיבה <strong>#${matchedBox.box_id}</strong> (${matchedBox.row_label || "כיתה"}) על גבי תמונת הכיתה!`;
        showToast(`נבחרה תיבה #${matchedBox.box_id} בתמונה!`);
    }
}

async function submitStudentCheckIn() {
    const checkbox = document.getElementById("presentCheckbox");
    if (!checkbox.checked) {
        showToast("יש לסמן את ה-Checkbox לאישור נוכחות בכיתה!", "error");
        return;
    }
    const studentName = document.getElementById("studentSelect").value;
    const boxId = parseInt(document.getElementById("seatBoxInput").value, 10) || null;
    const netMode = currentRole === "student_remote" ? "remote" : "hotspot";
    const simIp = currentRole === "student_remote" ? "84.108.22.91" : "192.168.137.42";

    const res = await fetch("/api/attendance/checkin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            student_name: studentName,
            claimed_box_id: boxId,
            network_mode: netMode,
            simulated_ip: simIp,
        }),
    });
    const data = await res.json();
    if (data.attendance) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
    }
    if (!res.ok || !data.ok) {
        showToast(data.error || "שגיאה בסימון נוכחות", "error");
    } else {
        showToast(`נוכחות אומתה בהצלחה עבור ${studentName} (תיבה #${boxId || "-"})!`);
    }
}

async function simulateRemoteSpoofAttempt() {
    const studentName = document.getElementById("studentSelect").value || "סטודנט מהבית";
    const res = await fetch("/api/attendance/checkin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            student_name: studentName,
            claimed_box_id: 8,
            network_mode: "remote",
            simulated_ip: "84.108.22.91",
        }),
    });
    const data = await res.json();
    if (data.attendance) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
    }
    showToast(data.error || "ניסיון דיווח מרחוק נחסם ע\"י NetworkGuard!", "error");
}

async function simulateScenario(scenario) {
    const res = await fetch("/api/attendance/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scenario }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        if (scenario === "match") {
            showToast("הודמתה התאמה מלאה: 36 סטודנטים דיווחו ב-Hotspot מול 36 ראשים בתמונה!");
        } else {
            showToast("הודמתה התנגשות מושבים על תיבה #5 בתמונה!", "error");
        }
    }
}

async function startNewSession() {
    const res = await fetch("/api/attendance/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast("נפתח סשן נוכחות חדש והופק קוד QR חדש!");
    }
}

function downloadAttendanceCSV() {
    window.location.href = "/api/attendance/export";
}

async function loadPresetRoster(preset) {
    const res = await fetch("/api/roster/upload", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preset }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`נטענה רשימת סטודנטים דינמית חדשה (${data.roster_count} סטודנטים)!`);
    }
}

function uploadCustomRosterCSV(event) {
    const file = event.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async (e) => {
        const csvText = e.target.result;
        const res = await fetch("/api/roster/upload", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                course_name: `קורס מותאם (${file.name})`,
                csv_text: csvText,
            }),
        });
        const data = await res.json();
        if (data.ok) {
            currentAppState.attendance = data.attendance;
            renderAttendance(data.attendance);
            showToast(`הועלתה רשימה דינמית מתוך ${file.name} (${data.roster_count} סטודנטים)!`);
        } else {
            showToast(data.error || "שגיאה בטעינת קובץ ה-CSV", "error");
        }
    };
    reader.readAsText(file, "UTF-8");
}

async function addDynamicStudent() {
    const nameInput = document.getElementById("newStudentName");
    const groupInput = document.getElementById("newStudentGroup");
    const name = nameInput.value.trim();
    if (!name) {
        showToast("נא להזין שם סטודנט להוספה", "error");
        return;
    }
    const res = await fetch("/api/roster/add", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            name,
            group: groupInput.value.trim() || "Main",
        }),
    });
    const data = await res.json();
    if (data.ok) {
        nameInput.value = "";
        groupInput.value = "";
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`הסטודנט/ית "${name}" נוסף/ה דינמית לרשימה!`);
    }
}

async function uploadClassroomPhoto(event) {
    const file = event.target.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append("photo", file);
    const res = await fetch("/api/attendance/photo", {
        method: "POST",
        body: formData,
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`ספירת הראשים הושלמה: זוהו ${data.photo_headcount} סטודנטים בתמונה!`);
    } else {
        showToast(data.error || "שגיאה בעיבוד התמונה", "error");
    }
}

async function reloadDemoPhoto() {
    const res = await fetch("/api/attendance/photo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ use_demo_photo: true }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`נטענה תמונת הכיתה מאוניברסיטת אריאל (${data.photo_headcount} סטודנטים זוהו)!`);
    }
}

// =====================================================================
// FEATURE 2: REAL-TIME & OFFLINE COMMENTS (+1 UPVOTES)
// =====================================================================

function renderComments(comments) {
    const container = document.getElementById("commentsListContainer");
    if (!comments || !comments.length) {
        container.innerHTML = `<p class="helper-text">טרם נשלחו הערות.</p>`;
        return;
    }
    container.innerHTML = comments
        .map(
            (c) => `
        <div class="comment-card ${c.resolved ? "resolved" : ""}">
            <div>
                <div>
                    <strong>${c.author}</strong>
                    <span class="badge ${c.mode === "offline" ? "badge-warning" : "badge-primary"}">
                        ${c.mode === "offline" ? "🏠 אופליין (מהבית)" : "⚡ בזמן אמת (בשיעור)"}
                    </span>
                    ${c.resolved ? `<span class="badge badge-success">✓ נענה ע"י המרצה</span>` : ""}
                    <small style="color:#64748b;margin-right:6px;">${c.created_at}</small>
                </div>
                <p style="margin-top:6px;">${c.text}</p>
            </div>
            <div class="btn-row">
                <button class="btn btn-outline btn-sm" onclick="upvoteComment('${c.comment_id}')">
                    👍 +1 (${c.upvotes})
                </button>
                <button class="btn btn-outline btn-sm" onclick="resolveComment('${c.comment_id}')">
                    ${c.resolved ? "בטל סימון" : "✓ סמן כנענה"}
                </button>
            </div>
        </div>
    `
        )
        .join("");
}

async function submitComment() {
    const author = document.getElementById("commentAuthor").value.trim() || "סטודנט";
    const text = document.getElementById("commentText").value.trim();
    const isAnon = document.getElementById("commentAnon").checked;
    const mode = currentRole === "student_remote" ? "offline" : "live";

    if (!text) {
        showToast("נא להזין תוכן להערה או לשאלה", "error");
        return;
    }
    const res = await fetch("/api/comments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ author, text, is_anonymous: isAnon, mode }),
    });
    const data = await res.json();
    if (data.ok) {
        document.getElementById("commentText").value = "";
        renderComments(data.comments);
        showToast("ההערה פורסמה בלוח הכיתתי!");
    }
}

async function upvoteComment(commentId) {
    const res = await fetch("/api/comments/upvote", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            comment_id: commentId,
            voter_key: voterDeviceKey + "-" + Math.random().toString(36).slice(2, 5),
        }),
    });
    const data = await res.json();
    if (data.ok) {
        renderComments(data.comments);
    }
}

async function resolveComment(commentId) {
    const res = await fetch("/api/comments/resolve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment_id: commentId }),
    });
    const data = await res.json();
    if (data.ok) {
        renderComments(data.comments);
    }
}

// =====================================================================
// FEATURE 3: ON-THE-SPOT IN-APP KISS POLLS
// =====================================================================

function renderPolls(poll) {
    const container = document.getElementById("activePollContainer");
    if (!poll) {
        container.innerHTML = `<p class="helper-text">אין סקר פעיל כרגע.</p>`;
        return;
    }

    const optionsHtml = poll.options
        .map((opt) => {
            const count = poll.votes[opt] || 0;
            const pct = poll.percentages[opt] || 0;
            return `
            <div class="poll-option-bar">
                <div class="form-row-between">
                    <strong>${opt}</strong>
                    <div>
                        <span style="margin-left:10px;font-weight:700;">${count} קולות (${pct}%)</span>
                        <button class="btn btn-primary btn-sm" onclick="voteInPoll('${poll.poll_id}', '${opt.replace(/'/g, "\\'")}')">
                            הצבע 🗳️
                        </button>
                    </div>
                </div>
                <div class="poll-bar-track">
                    <div class="poll-bar-fill" style="width: ${pct}%;"></div>
                </div>
            </div>
        `;
        })
        .join("");

    container.innerHTML = `
        <h3>${poll.question}</h3>
        <p class="helper-text">סה"כ הצבעות עד כה: <strong>${poll.total_votes}</strong> · מוצג חי בתוך האתר</p>
        ${optionsHtml}
    `;
}

async function launchPresetPoll(presetKey) {
    const res = await fetch("/api/polls", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preset_key: presetKey }),
    });
    const data = await res.json();
    if (data.ok) {
        renderPolls(data.active_poll);
        showToast("סקר מהיר חדש הופעל באתר!");
    }
}

async function launchCustomPoll() {
    const q = document.getElementById("customPollQuestion").value.trim();
    const optsRaw = document.getElementById("customPollOptions").value;
    const options = optsRaw
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
    if (!q || options.length < 2) {
        showToast("נא להזין שאלה ולפחות 2 אפשרויות מופרדות בפסיק", "error");
        return;
    }
    const res = await fetch("/api/polls", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, options }),
    });
    const data = await res.json();
    if (data.ok) {
        renderPolls(data.active_poll);
        showToast("סקר מותאם אישית הופעל באתר!");
    }
}

async function voteInPoll(pollId, option) {
    const res = await fetch("/api/polls/vote", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            poll_id: pollId,
            option,
            voter_key: "VOTE-" + Math.random().toString(36).slice(2, 8),
        }),
    });
    const data = await res.json();
    if (data.ok) {
        renderPolls(data.active_poll);
        showToast(`הצבעתך ("${option}") נקלטה בסקר!`);
    } else {
        showToast(data.error || "שגיאה בהצבעה", "error");
    }
}

// =====================================================================
// FEATURE 4: ML / LLM CLASS VIDEO SUMMARY
// =====================================================================

function renderSummaries(summaries) {
    const container = document.getElementById("summariesContainer");
    if (!summaries || !summaries.length) {
        container.innerHTML = `<p class="helper-text">טרם הופקו סיכומי שיעור.</p>`;
        return;
    }
    container.innerHTML = summaries
        .map(
            (s) => `
        <div class="summary-box">
            <div class="form-row-between">
                <h3>📌 ${s.title}</h3>
                <span class="badge badge-primary">${s.engine_used}</span>
            </div>
            <p style="margin:8px 0;">${s.overview}</p>
            <strong>🔑 מושגי מפתח שנלמדו בשיעור:</strong>
            <ul>${s.key_concepts.map((c) => `<li>${c}</li>`).join("")}</ul>
            <strong>❓ שאלות מרכזיות שעלו מהסטודנטים:</strong>
            <ul>${s.questions_raised.map((q) => `<li>${q}</li>`).join("")}</ul>
            <strong>✅ משימות להמשך (Action Items):</strong>
            <ul>${s.action_items.map((a) => `<li>${a}</li>`).join("")}</ul>
        </div>
    `
        )
        .join("");
}

async function loadSampleTranscript() {
    const res = await fetch("/api/video/summarize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            title: "הרצאה מוקלטת — תכנון ארכיטקטורה ו-KISS (Zoom Recording)",
            use_sample_transcript: true,
        }),
    });
    const data = await res.json();
    if (data.ok) {
        renderSummaries(data.summaries);
        showToast("תמלול הדוגמה נותח והופק סיכום שיעור מובנה!");
    }
}

async function generateVideoSummary() {
    const title = document.getElementById("videoTitleInput").value.trim();
    const transcript = document.getElementById("videoTranscriptInput").value.trim();
    if (!transcript) {
        await loadSampleTranscript();
        return;
    }
    const res = await fetch("/api/video/summarize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, transcript_text: transcript }),
    });
    const data = await res.json();
    if (data.ok) {
        renderSummaries(data.summaries);
        showToast("הופק סיכום שיעור חכם מבוסס LLM!");
    }
}

// =====================================================================
// FEATURE 5: DEEP LLM HOMEWORK REVIEW & PEER COMPARISON
// =====================================================================

function renderHomework(comp) {
    if (!comp) return;
    document.getElementById("homeworkInsightBanner").textContent = comp.comparison_insights;

    const tbody = document.getElementById("homeworkTableBody");
    tbody.innerHTML = "";
    (comp.ranked_reviews || []).forEach((r, idx) => {
        const tr = document.createElement("tr");
        const strengthsHtml = r.strengths.map((s) => `<div>✅ ${s}</div>`).join("");
        const impHtml = r.improvements.map((i) => `<div style="color:#b45309;">💡 ${i}</div>`).join("");
        tr.innerHTML = `
            <td><strong>#${idx + 1}</strong></td>
            <td><strong>${r.student_name}</strong></td>
            <td><a href="${r.repo_url}" target="_blank" rel="noopener">${r.repo_url}</a></td>
            <td><span class="badge badge-primary">${r.oop_score}/100</span></td>
            <td><span class="badge badge-primary">${r.docs_score}/100</span></td>
            <td><span class="badge badge-primary">${r.tests_score}/100</span></td>
            <td><span class="badge badge-success" style="font-size:0.9rem;">${r.overall_score}/100</span></td>
            <td>${strengthsHtml}${impHtml}</td>
        `;
        tbody.appendChild(tr);
    });
}

async function submitHomeworkReview() {
    const studentName = document.getElementById("hwStudentName").value.trim() || "סטודנט";
    const repoUrl = document.getElementById("hwRepoUrl").value.trim();
    if (!repoUrl) {
        showToast("נא להזין כתובת מאגר GitHub לבדיקה והשוואה", "error");
        return;
    }
    const res = await fetch("/api/homework/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ student_name: studentName, repo_url: repoUrl }),
    });
    const data = await res.json();
    if (data.ok) {
        renderHomework(data.homework_comparison);
        showToast(`המאגר של ${studentName} נותח והושווה לשאר הכיתה (נגיש גם מהבית)!`);
    }
}
