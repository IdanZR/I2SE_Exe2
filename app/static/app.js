// I2SE Ex2 — Clean University Teaching Portal Client Logic

let currentAppState = null;
let isLecturerAuthenticated = false;
let studentNetworkMode = "hotspot"; // "hotspot" | "remote"
let pinsVisible = true;
let selectedPinId = 1;
let voterDeviceKey = "DEV-" + Math.random().toString(36).substring(2, 9).toUpperCase();

document.addEventListener("DOMContentLoaded", () => {
    applyRoleVisibility();
    refreshState();
});

function showToast(message, type = "success") {
    const box = document.getElementById("toastBox");
    box.textContent = message;
    box.className = `toast ${type}`;
    setTimeout(() => {
        box.className = "toast hidden";
    }, 5000);
}

function switchTab(tabId) {
    document.querySelectorAll(".nav-tab").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-tab") === tabId);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.id === tabId);
    });
}

// =====================================================================
// LECTURER AUTHENTICATION (PROTECTS LECTURER DASHBOARD FROM STUDENTS)
// =====================================================================

function openLecturerModal() {
    document.getElementById("lecturerAuthError").classList.add("hidden");
    document.getElementById("lecturerModal").classList.remove("hidden");
    document.getElementById("lecturerPassInput").focus();
}

function closeLecturerModal() {
    document.getElementById("lecturerModal").classList.add("hidden");
}

async function verifyLecturerLogin() {
    const passcode = document.getElementById("lecturerPassInput").value.trim();
    const errBox = document.getElementById("lecturerAuthError");
    try {
        const res = await fetch("/api/auth/lecturer", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ passcode }),
        });
        const data = await res.json();
        if (res.ok && data.ok) {
            isLecturerAuthenticated = true;
            closeLecturerModal();
            applyRoleVisibility();
            renderAll();
            showToast("התחברת בהצלחה למסך הניהול של המרצה!");
        } else {
            errBox.textContent = data.error || "קוד מרצה שגוי";
            errBox.classList.remove("hidden");
        }
    } catch (e) {
        errBox.textContent = "שגיאת תקשורת באימות מרצה";
        errBox.classList.remove("hidden");
    }
}

function logoutLecturer() {
    isLecturerAuthenticated = false;
    applyRoleVisibility();
    renderAll();
    showToast("יצאת ממצב מרצה — כעת מוצג מסך הסטודנט הנקי.");
}

function applyRoleVisibility() {
    document.querySelectorAll(".lecturer-only").forEach((el) => {
        el.classList.toggle("hidden", !isLecturerAuthenticated);
    });
    document.getElementById("lecturerLoginBtn").classList.toggle("hidden", isLecturerAuthenticated);
    document.getElementById("lecturerLogoutBtn").classList.toggle("hidden", !isLecturerAuthenticated);
}

function setStudentNetworkMode(mode) {
    studentNetworkMode = mode;
    document.getElementById("netHotspotBtn").classList.toggle("active", mode === "hotspot");
    document.getElementById("netRemoteBtn").classList.toggle("active", mode === "remote");

    const netBadge = document.getElementById("studentNetBadge");
    const remoteAlert = document.getElementById("remoteLockNotice");

    if (mode === "hotspot") {
        netBadge.className = "badge badge-success";
        netBadge.textContent = "🟢 מחובר ל-Hotspot הכיתתי";
        remoteAlert.classList.add("hidden");
    } else {
        netBadge.className = "badge badge-danger";
        netBadge.textContent = "🏠 חיבור מהבית (רשת חיצונית)";
        remoteAlert.classList.remove("hidden");
    }
}

// =====================================================================
// STATE REFRESH & RENDERING
// =====================================================================

async function refreshState() {
    try {
        const res = await fetch("/api/state");
        const data = await res.json();
        currentAppState = data;
        renderAll();
    } catch (err) {
        console.error("Failed to fetch state:", err);
    }
}

function renderAll() {
    if (!currentAppState) return;
    renderAttendance(currentAppState.attendance);
    renderComments(currentAppState.comments);
    renderPolls(currentAppState.active_poll);
    renderSummaries(currentAppState.summaries);
    renderHomework(currentAppState.homework_comparison);
}

// =====================================================================
// FEATURE 1: ATTENDANCE & INTERACTIVE SOCIAL PINS ON CLASSROOM PHOTO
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
        valCard.className = "metric-box validation-box verified";
    } else if (
        att.validation.seat_collisions.length > 0 ||
        att.validation.reported_count > (att.photo_headcount || 0)
    ) {
        valCard.className = "metric-box validation-box alert";
    } else {
        valCard.className = "metric-box validation-box";
    }

    document.getElementById("sessionIdText").textContent = att.session_id;
    document.getElementById("hotspotUrlText").textContent = att.qr_url;
    document.getElementById("qrSvgContainer").innerHTML = att.qr_svg;

    const photoImg = document.getElementById("classroomPhotoImg");
    if (att.annotated_photo_b64 && photoImg.src !== att.annotated_photo_b64) {
        photoImg.src = att.annotated_photo_b64;
    }

    // Map check-ins by student name and by claimed box ID
    const checkedInMap = {};
    const boxClaims = {};
    att.check_ins.forEach((c) => {
        checkedInMap[c.student_name] = c;
        if (c.claimed_box_id) {
            if (!boxClaims[c.claimed_box_id]) boxClaims[c.claimed_box_id] = [];
            boxClaims[c.claimed_box_id].push(c.student_name);
        }
    });

    // Populate student dropdown
    const select = document.getElementById("studentSelect");
    const prevValue = select.value;
    select.innerHTML = "";
    att.roster.forEach((st, idx) => {
        const opt = document.createElement("option");
        opt.value = st.name;
        const chk = checkedInMap[st.name];
        opt.textContent = chk
            ? `✓ ${st.name} (תויג במושב #${chk.claimed_box_id || "-"})`
            : `${idx + 1}. ${st.name} (${st.group})`;
        select.appendChild(opt);
    });
    if (prevValue && Array.from(select.options).some((o) => o.value === prevValue)) {
        select.value = prevValue;
    }

    // Render Social Tagged Pills under the check-in button
    document.getElementById("taggedCountLabel").textContent = att.check_ins.length;
    const pillsWrap = document.getElementById("socialTaggedPills");
    if (!att.check_ins.length) {
        pillsWrap.innerHTML = `<span class="helper-text">טרם תויגו סטודנטים בסשן זה — היה הראשון לתייג את עצמך!</span>`;
    } else {
        pillsWrap.innerHTML = att.check_ins
            .map(
                (c) =>
                    `<span class="social-user-pill">✓ ${c.student_name} <strong>#${c.claimed_box_id || "-"}</strong></span>`
            )
            .join("");
    }

    // Render Non-Overlapping Interactive Social Pins on the Classroom Photo
    renderSocialPhotoPins(att.detected_boxes || [], boxClaims);

    // Render Lecturer Table
    const tbody = document.getElementById("attendanceTableBody");
    tbody.innerHTML = "";
    att.roster.forEach((st) => {
        const chk = checkedInMap[st.name];
        const tr = document.createElement("tr");
        let statusBadge = `<span class="badge badge-warning">טרם סרק</span>`;
        let boxText = "-";
        let ipText = "-";

        if (chk) {
            const owners = chk.claimed_box_id ? boxClaims[chk.claimed_box_id] || [] : [];
            if (owners.length > 1) {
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

function renderSocialPhotoPins(boxes, boxClaims) {
    const overlay = document.getElementById("socialPinsOverlay");
    if (!pinsVisible || !boxes.length) {
        overlay.innerHTML = "";
        return;
    }

    const img = document.getElementById("classroomPhotoImg");
    const natW = img.naturalWidth || 2000;
    const natH = img.naturalHeight || 1500;

    overlay.innerHTML = boxes
        .map((b) => {
            // Place pin on lower torso/collar (72% down the bounding box) so faces are NEVER covered!
            const cxPct = (((b.x1 + b.x2) / 2) / natW) * 100;
            const cyPct = ((b.y1 + (b.y2 - b.y1) * 0.72) / natH) * 100;

            const owners = boxClaims[b.box_id] || [];
            let stateClass = "";
            let labelHtml = `${b.box_id}`;
            let tooltipText = `מושב #${b.box_id} (${b.row_label || "כיתה"}) — פנוי לבחירה`;

            if (owners.length > 1) {
                stateClass = "collision";
                labelHtml = `⚠️ ${b.box_id}`;
                tooltipText = `התנגשות מושב #${b.box_id}: ${owners.join(" + ")}`;
            } else if (owners.length === 1) {
                stateClass = "claimed";
                const firstName = owners[0].split(" ")[0];
                labelHtml = `✓ ${firstName}`;
                tooltipText = `מושב #${b.box_id} — ${owners[0]}`;
            } else if (Number(selectedPinId) === Number(b.box_id)) {
                stateClass = "selected";
            }

            return `
                <button type="button"
                    class="social-pin ${stateClass}"
                    style="left: ${cxPct.toFixed(2)}%; top: ${cyPct.toFixed(2)}%;"
                    onclick="selectPinFromPhoto(event, ${b.box_id}, '${b.row_label || "כיתה"}')">
                    <span>${labelHtml}</span>
                    <span class="pin-tooltip">${tooltipText}</span>
                </button>
            `;
        })
        .join("");
}

function selectPinFromPhoto(event, boxId, rowLabel) {
    event.stopPropagation();
    selectedPinId = boxId;
    document.getElementById("seatBoxInput").value = boxId;
    document.getElementById("selectedBoxBanner").innerHTML =
        `מושב נבחר: <strong>#${boxId}</strong> (${rowLabel})`;
    if (currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
}

function highlightSelectedPin(val) {
    selectedPinId = parseInt(val, 10) || 1;
    document.getElementById("selectedBoxBanner").innerHTML = `מושב נבחר: <strong>#${selectedPinId}</strong>`;
    if (currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
}

function togglePhotoPins() {
    pinsVisible = !pinsVisible;
    if (currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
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

    let closest = null;
    let minDist = Infinity;
    for (const b of boxes) {
        const cx = (b.x1 + b.x2) / 2;
        const cy = b.y1 + (b.y2 - b.y1) * 0.72;
        const dist = Math.hypot(realX - cx, realY - cy);
        if (dist < minDist) {
            minDist = dist;
            closest = b;
        }
    }
    if (closest) {
        selectPinFromPhoto(event, closest.box_id, closest.row_label || "כיתה");
    }
}

async function submitStudentCheckIn() {
    const checkbox = document.getElementById("presentCheckbox");
    if (!checkbox.checked) {
        showToast("יש לסמן את תיבת האישור לפני שליחת הנוכחות!", "error");
        return;
    }
    const studentName = document.getElementById("studentSelect").value;
    const boxId = parseInt(document.getElementById("seatBoxInput").value, 10) || null;
    const simIp = studentNetworkMode === "remote" ? "84.108.22.91" : "192.168.137.42";

    const res = await fetch("/api/attendance/checkin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            student_name: studentName,
            claimed_box_id: boxId,
            network_mode: studentNetworkMode,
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
        showToast(`נוכחות אומתה! תויגת במושב #${boxId} כ-${studentName}.`);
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
    showToast(data.error || "ניסיון דיווח מרחוק נחסם!", "error");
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
            showToast("הודמתה התאמה מלאה: 36/36 סטודנטים תויגו בתמונה ואומתו!");
        } else {
            showToast("הודמתה התנגשות מושבים על סיכה #5 בתמונה!", "error");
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
        showToast(`נטענה רשימת סטודנטים דינמית (${data.roster_count} סטודנטים)!`);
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
                course_name: `קורס (${file.name})`,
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

// =====================================================================
// FEATURE 2: Q&A AND SUGGESTIONS (+1 UPVOTES)
// =====================================================================

function renderComments(comments) {
    const container = document.getElementById("commentsListContainer");
    if (!comments || !comments.length) {
        container.innerHTML = `<p class="helper-text">טרם נשלחו שאלות.</p>`;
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
                        ${c.mode === "offline" ? "🏠 אופליין" : "⚡ בשיעור"}
                    </span>
                    ${c.resolved ? `<span class="badge badge-success">✓ נענה</span>` : ""}
                    <small style="color:#64748b;margin-right:6px;">${c.created_at}</small>
                </div>
                <p style="margin-top:6px;">${c.text}</p>
            </div>
            <div class="btn-row">
                <button class="btn btn-outline btn-sm" onclick="upvoteComment('${c.comment_id}')">
                    👍 +1 (${c.upvotes})
                </button>
                ${
                    isLecturerAuthenticated
                        ? `<button class="btn btn-outline btn-sm" onclick="resolveComment('${c.comment_id}')">
                            ${c.resolved ? "בטל סימון" : "✓ סמן כנענה"}
                           </button>`
                        : ""
                }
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
    const mode = studentNetworkMode === "remote" ? "offline" : "live";

    if (!text) {
        showToast("נא להזין תוכן לשאלה", "error");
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
        currentAppState.comments = data.comments;
        renderComments(data.comments);
        showToast("השאלה פורסמה בלוח הכיתה!");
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
        currentAppState.comments = data.comments;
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
        currentAppState.comments = data.comments;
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
                            הצבע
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
        <h3 style="margin-bottom:4px;">${poll.question}</h3>
        <p class="helper-text">סה"כ הצבעות: <strong>${poll.total_votes}</strong></p>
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
        currentAppState.active_poll = data.active_poll;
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
        currentAppState.active_poll = data.active_poll;
        renderPolls(data.active_poll);
        showToast("הסקר החדש הופעל באתר!");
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
        currentAppState.active_poll = data.active_poll;
        renderPolls(data.active_poll);
        showToast(`הצבעתך ("${option}") נקלטה!`);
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
            <strong>🔑 מושגי מפתח:</strong>
            <ul>${s.key_concepts.map((c) => `<li>${c}</li>`).join("")}</ul>
            <strong>❓ שאלות שעלו בשיעור:</strong>
            <ul>${s.questions_raised.map((q) => `<li>${q}</li>`).join("")}</ul>
            <strong>✅ משימות להמשך:</strong>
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
        currentAppState.summaries = data.summaries;
        renderSummaries(data.summaries);
        showToast("תמלול הדוגמה נותח והופק סיכום מובנה!");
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
        currentAppState.summaries = data.summaries;
        renderSummaries(data.summaries);
        showToast("הופק סיכום שיעור חכם!");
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
        const strengthsHtml = r.strengths.map((s) => `<div>✓ ${s}</div>`).join("");
        const impHtml = r.improvements.map((i) => `<div style="color:#b45309;">• ${i}</div>`).join("");
        tr.innerHTML = `
            <td><strong>#${idx + 1}</strong></td>
            <td><strong>${r.student_name}</strong></td>
            <td><a href="${r.repo_url}" target="_blank" rel="noopener">${r.repo_url}</a></td>
            <td><span class="badge badge-primary">${r.oop_score}</span></td>
            <td><span class="badge badge-primary">${r.docs_score}</span></td>
            <td><span class="badge badge-primary">${r.tests_score}</span></td>
            <td><span class="badge badge-success">${r.overall_score}/100</span></td>
            <td>${strengthsHtml}${impHtml}</td>
        `;
        tbody.appendChild(tr);
    });
}

async function submitHomeworkReview() {
    const studentName = document.getElementById("hwStudentName").value.trim() || "סטודנט";
    const repoUrl = document.getElementById("hwRepoUrl").value.trim();
    if (!repoUrl) {
        showToast("נא להזין כתובת מאגר GitHub לבדיקה", "error");
        return;
    }
    const res = await fetch("/api/homework/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ student_name: studentName, repo_url: repoUrl }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.homework_comparison = data.homework_comparison;
        renderHomework(data.homework_comparison);
        showToast(`המאגר של ${studentName} נותח והושווה לשאר הכיתה!`);
    }
}
