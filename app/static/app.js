// I2SE Ex2 — Ariel SmartClass Client Logic (Authenticated Student & Lecturer Portal)

let currentUser = null; // { first_name, last_name, full_name, email, role: "student"|"lecturer" }
let currentAppState = null;
let loginMode = "student"; // "student" | "lecturer"
let studentNetworkMode = "hotspot"; // "hotspot" | "remote"
let pinsVisible = true;
let selectedPinId = 1;
let commentFilter = "all"; // "all" | "open" | "resolved"
let pollTimer = null;

document.addEventListener("DOMContentLoaded", () => {
    // Restore session if available in sessionStorage
    const saved = sessionStorage.getItem("smartclass_user");
    if (saved) {
        try {
            currentUser = JSON.parse(saved);
            enterPortal();
            return;
        } catch (e) {
            sessionStorage.removeItem("smartclass_user");
        }
    }
});

function showToast(message, type = "success") {
    const box = document.getElementById("toastBox");
    if (!box) return;
    box.textContent = message;
    box.className = `toast ${type}`;
    setTimeout(() => {
        box.className = "toast hidden";
    }, 5000);
}

// =====================================================================
// 1. DEDICATED FULL-SCREEN LOGIN PAGE LOGIC
// =====================================================================

function setLoginMode(mode) {
    loginMode = mode;
    document.getElementById("loginTabStudent").classList.toggle("active", mode === "student");
    document.getElementById("loginTabLecturer").classList.toggle("active", mode === "lecturer");
    document.getElementById("lecturerPassGroup").classList.toggle("hidden", mode !== "lecturer");
    document.getElementById("loginErrorBox").classList.add("hidden");
}

function quickLogin(profile) {
    if (profile === "lecturer") {
        setLoginMode("lecturer");
        document.getElementById("loginFirstName").value = 'ד"ר בועז';
        document.getElementById("loginLastName").value = "בן-משה";
        document.getElementById("loginEmail").value = "boaz@ariel.ac.il";
        document.getElementById("loginPasscode").value = "1234";
    } else if (profile === "student1") {
        setLoginMode("student");
        document.getElementById("loginFirstName").value = "עידן";
        document.getElementById("loginLastName").value = "כהן";
        document.getElementById("loginEmail").value = "idan@ariel.ac.il";
    } else if (profile === "student2") {
        setLoginMode("student");
        document.getElementById("loginFirstName").value = "נועה";
        document.getElementById("loginLastName").value = "לוי";
        document.getElementById("loginEmail").value = "noa@ariel.ac.il";
    }
    document.getElementById("loginForm").requestSubmit();
}

async function handleLoginSubmit(event) {
    event.preventDefault();
    const firstName = document.getElementById("loginFirstName").value.trim();
    const lastName = document.getElementById("loginLastName").value.trim();
    const email = document.getElementById("loginEmail").value.trim().toLowerCase();
    const passcode = document.getElementById("loginPasscode").value.trim();
    const errBox = document.getElementById("loginErrorBox");
    errBox.classList.add("hidden");

    try {
        const res = await fetch("/api/auth/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                first_name: firstName,
                last_name: lastName,
                email,
                passcode: loginMode === "lecturer" ? passcode : "",
                is_lecturer_login: loginMode === "lecturer",
            }),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
            errBox.textContent = data.error || "שגיאה בהתחברות";
            errBox.classList.remove("hidden");
            return;
        }
        currentUser = data.user;
        sessionStorage.setItem("smartclass_user", JSON.stringify(currentUser));
        enterPortal();
    } catch (err) {
        errBox.textContent = "שגיאת תקשורת מול השרת";
        errBox.classList.remove("hidden");
    }
}

function enterPortal() {
    document.getElementById("loginScreen").classList.add("hidden");
    document.getElementById("appShell").classList.remove("hidden");

    // Populate top user badge
    const initials =
        (currentUser.first_name[0] || "") + (currentUser.last_name[0] || "");
    document.getElementById("userAvatarCircle").textContent = initials;
    document.getElementById("userFullNameLabel").textContent = currentUser.full_name;
    document.getElementById("userEmailLabel").textContent = currentUser.email;

    const rolePill = document.getElementById("userRolePill");
    if (currentUser.role === "lecturer") {
        rolePill.className = "role-tag lecturer";
        rolePill.textContent = "מרצה הקורס";
    } else {
        rolePill.className = "role-tag student";
        rolePill.textContent = "סטודנט/ית";
    }

    // Bind identity to Student Check-In, Q&A, and Homework forms
    document.getElementById("loggedInStudentDisplay").textContent = currentUser.full_name;
    document.getElementById("loggedInEmailDisplay").textContent = currentUser.email;
    document.getElementById("closedStudentName").textContent =
        `${currentUser.full_name} (${currentUser.email})`;
    document.getElementById("qaAuthorBadge").textContent =
        `${currentUser.full_name} (${currentUser.email})`;
    document.getElementById("hwStudentName").value = currentUser.full_name;

    applyRoleVisibility();
    refreshState();

    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(refreshState, 3500);
}

function handleLogout() {
    currentUser = null;
    sessionStorage.removeItem("smartclass_user");
    if (pollTimer) clearInterval(pollTimer);
    document.getElementById("appShell").classList.add("hidden");
    document.getElementById("loginScreen").classList.remove("hidden");
}

function applyRoleVisibility() {
    const isLecturer = currentUser && currentUser.role === "lecturer";
    document.querySelectorAll(".lecturer-only").forEach((el) => {
        el.classList.toggle("hidden", !isLecturer);
    });
    document.getElementById("studentSelfIdentityBox").classList.toggle("hidden", isLecturer);
}

function switchTab(tabId) {
    document.querySelectorAll(".nav-pill").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-tab") === tabId);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.id === tabId);
    });
}

function setStudentNetworkMode(mode) {
    studentNetworkMode = mode;
    document.getElementById("netHotspotBtn").classList.toggle("active", mode === "hotspot");
    document.getElementById("netRemoteBtn").classList.toggle("active", mode === "remote");

    const netBadge = document.getElementById("studentNetBadge");
    const remoteAlert = document.getElementById("remoteLockNotice");

    if (mode === "hotspot") {
        netBadge.className = "pill-badge emerald";
        netBadge.textContent = "🟢 Hotspot כיתתי";
        remoteAlert.classList.add("hidden");
    } else {
        netBadge.className = "pill-badge crimson";
        netBadge.textContent = "🏠 חיבור מהבית";
        remoteAlert.classList.remove("hidden");
    }
}

// =====================================================================
// 2. STATE SYNC & RENDERING
// =====================================================================

async function refreshState() {
    if (!currentUser) return;
    try {
        const res = await fetch(
            `/api/state?viewer_email=${encodeURIComponent(currentUser.email)}`,
            { headers: { "X-User-Email": currentUser.email } }
        );
        const data = await res.json();
        currentAppState = data;
        renderAll();
    } catch (err) {
        console.error("State sync error:", err);
    }
}

function renderAll() {
    if (!currentAppState || !currentUser) return;
    renderAttendance(currentAppState.attendance);
    renderComments(currentAppState.comments);
    renderPolls(currentAppState.active_poll);
    renderSummaries(currentAppState.summaries);
    renderHomework(currentAppState.homework_comparison);
}

// =====================================================================
// 3. FEATURE 1: LECTURER-GATED ATTENDANCE & SOCIAL PHOTO PINS
// =====================================================================

function renderAttendance(att) {
    if (!att) return;
    const isLecturer = currentUser.role === "lecturer";
    const isOpen = Boolean(att.is_open);

    // Top Nav Status Dot
    const navDot = document.getElementById("navAttendanceStatusDot");
    navDot.className = `status-dot ${isOpen ? "open" : "closed"}`;
    document.getElementById("navCourseSubtitle").textContent = att.course_name;

    // Show/Hide Student Waiting Screen vs Active Attendance Workspace
    const closedGateCard = document.getElementById("studentClosedGateCard");
    const activeWorkspace = document.getElementById("activeAttendanceWorkspace");

    if (!isLecturer && !isOpen) {
        closedGateCard.classList.remove("hidden");
        activeWorkspace.classList.add("hidden");
    } else {
        closedGateCard.classList.add("hidden");
        activeWorkspace.classList.remove("hidden");
    }

    // Update Lecturer Master Gate Toggle Button & KPIs
    const toggleBtn = document.getElementById("masterToggleOpenBtn");
    const kpiState = document.getElementById("kpiSessionState");
    if (isOpen) {
        toggleBtn.className = "btn-gate-toggle open";
        toggleBtn.innerHTML = "🔒 סגור כעת את סימון הנוכחות לסטודנטים";
        kpiState.className = "kpi-status open";
        kpiState.textContent = "🟢 פתוח לסימון בכיתה!";
    } else {
        toggleBtn.className = "btn-gate-toggle closed";
        toggleBtn.innerHTML = "🔓 פתח כעת את סימון הנוכחות לסטודנטים";
        kpiState.className = "kpi-status closed";
        kpiState.textContent = "🔒 סגור לסטודנטים";
    }

    document.getElementById("kpiCourseName").textContent = att.course_name;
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
        valCard.className = "kpi-card validation-kpi verified";
    } else if (
        att.validation.seat_collisions.length > 0 ||
        att.validation.reported_count > (att.photo_headcount || 0)
    ) {
        valCard.className = "kpi-card validation-kpi alert";
    } else {
        valCard.className = "kpi-card validation-kpi";
    }

    document.getElementById("sessionIdText").textContent = att.session_id;
    document.getElementById("hotspotUrlText").textContent = att.qr_url;
    document.getElementById("qrSvgContainer").innerHTML = att.qr_svg;

    const photoImg = document.getElementById("classroomPhotoImg");
    if (att.annotated_photo_b64 && photoImg.src !== att.annotated_photo_b64) {
        photoImg.src = att.annotated_photo_b64;
    }

    const checkedInMap = {};
    const boxClaims = {};
    att.check_ins.forEach((c) => {
        checkedInMap[c.student_name] = c;
        if (c.claimed_box_id) {
            if (!boxClaims[c.claimed_box_id]) boxClaims[c.claimed_box_id] = [];
            boxClaims[c.claimed_box_id].push(c.student_name);
        }
    });

    // Lecturer student selector (only used when lecturer tests check-in)
    const select = document.getElementById("studentSelect");
    const prevVal = select.value;
    select.innerHTML = "";
    att.roster.forEach((st, idx) => {
        const opt = document.createElement("option");
        opt.value = st.name;
        const chk = checkedInMap[st.name];
        opt.textContent = chk
            ? `✓ ${st.name} (מושב #${chk.claimed_box_id || "-"})`
            : `${idx + 1}. ${st.name} (${st.group})`;
        select.appendChild(opt);
    });
    if (prevVal && Array.from(select.options).some((o) => o.value === prevVal)) {
        select.value = prevVal;
    }

    // Social Tagged Pills
    document.getElementById("taggedCountLabel").textContent = att.check_ins.length;
    const pillsWrap = document.getElementById("socialTaggedPills");
    if (!att.check_ins.length) {
        pillsWrap.innerHTML = `<span class="text-muted">טרם תויגו סטודנטים בסשן זה.</span>`;
    } else {
        pillsWrap.innerHTML = att.check_ins
            .map(
                (c) =>
                    `<span class="social-user-pill">✓ ${c.student_name} <strong>#${c.claimed_box_id || "-"}</strong></span>`
            )
            .join("");
    }

    renderSocialPhotoPins(att.detected_boxes || [], boxClaims);

    // Lecturer Attendance Table
    const tbody = document.getElementById("attendanceTableBody");
    tbody.innerHTML = "";
    att.roster.forEach((st) => {
        const chk = checkedInMap[st.name];
        const tr = document.createElement("tr");
        let statusBadge = `<span class="pill-badge amber">טרם סרק</span>`;
        let boxText = "-";
        let ipText = "-";

        if (chk) {
            const owners = chk.claimed_box_id ? boxClaims[chk.claimed_box_id] || [] : [];
            if (owners.length > 1) {
                statusBadge = `<span class="pill-badge crimson">⚠️ התנגשות מושב #${chk.claimed_box_id}</span>`;
            } else {
                statusBadge = `<span class="pill-badge emerald">נוכח מאומת ✓</span>`;
            }
            boxText = chk.claimed_box_id ? `<strong>#${chk.claimed_box_id}</strong>` : "-";
            ipText = `<code>${chk.client_ip}</code>`;
        }

        tr.innerHTML = `
            <td>${st.student_id}</td>
            <td><strong>${st.name}</strong></td>
            <td class="dir-ltr">${st.email || "-"}</td>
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
        `🎯 מושב נבחר: <strong>#${boxId}</strong> (${rowLabel})`;
    if (currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
}

function highlightSelectedPin(val) {
    selectedPinId = parseInt(val, 10) || 1;
    document.getElementById("selectedBoxBanner").innerHTML =
        `🎯 מושב נבחר: <strong>#${selectedPinId}</strong>`;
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

async function toggleAttendanceOpenState() {
    const res = await fetch("/api/attendance/toggle", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        if (data.is_open) {
            showToast("🔓 רישום הנוכחות נפתח! כעת הסטודנטים בכיתה רואים את התמונה ויכולים לסמן נוכחות.");
        } else {
            showToast("🔒 רישום הנוכחות נסגר לסטודנטים.");
        }
    }
}

async function submitStudentCheckIn() {
    const checkbox = document.getElementById("presentCheckbox");
    if (!checkbox.checked) {
        showToast("יש לסמן את תיבת האישור לפני שליחת הנוכחות!", "error");
        return;
    }

    const isLecturer = currentUser && currentUser.role === "lecturer";
    const studentName = isLecturer
        ? document.getElementById("studentSelect").value
        : currentUser.full_name;
    const studentEmail = isLecturer ? "" : currentUser.email;
    const boxId = parseInt(document.getElementById("seatBoxInput").value, 10) || null;
    const simIp = studentNetworkMode === "remote" ? "84.108.22.91" : "192.168.137.42";

    const res = await fetch("/api/attendance/checkin", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser ? currentUser.email : "",
        },
        body: JSON.stringify({
            student_name: studentName,
            student_email: studentEmail,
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
        showToast(`✓ הנוכחות אומתה! תויגת במושב #${boxId} כ-${studentName}.`);
    }
}

async function simulateRemoteSpoofAttempt() {
    const studentName =
        (currentUser && currentUser.full_name) || "סטודנט מהבית";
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
        showToast("נפתח סשן נוכחות חדש!");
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
        showToast(
            `📸 התמונה הועלתה, זוהו ${data.photo_headcount} סטודנטים, וסימון הנוכחות נפתח לכיתה!`
        );
    } else {
        showToast(data.error || "שגיאה בעיבוד התמונה", "error");
    }
}

// =====================================================================
// 4. FEATURE 2: CLASSROOM Q&A (1 LIKE PER LOGGED-IN USER + REPLIES & PINNING)
// =====================================================================

function setCommentFilter(filter) {
    commentFilter = filter;
    document.querySelectorAll(".filter-pill").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-filter") === filter);
    });
    if (currentAppState) renderComments(currentAppState.comments);
}

function renderComments(comments) {
    const container = document.getElementById("commentsListContainer");
    if (!comments || !comments.length) {
        container.innerHTML = `<p class="text-muted">טרם פורסמו שאלות בלוח הכיתה.</p>`;
        return;
    }

    const isLecturer = currentUser && currentUser.role === "lecturer";
    const filtered = comments.filter((c) => {
        if (commentFilter === "open") return !c.resolved;
        if (commentFilter === "resolved") return c.resolved;
        return true;
    });

    if (!filtered.length) {
        container.innerHTML = `<p class="text-muted">אין שאלות התואמות לסינון שנבחר.</p>`;
        return;
    }

    container.innerHTML = filtered
        .map((c) => {
            const likedClass = c.liked_by_me ? "liked-active" : "";
            const likeLabel = c.liked_by_me
                ? `👍 אהבת (${c.upvotes})`
                : `👍 לייק +1 (${c.upvotes})`;

            return `
            <div class="qa-item-card ${c.pinned ? "pinned" : ""} ${c.resolved ? "resolved" : ""}">
                <div class="form-row-between">
                    <div>
                        ${c.pinned ? `<span class="pill-badge amber">📌 מוצמד לראש הלוח</span>` : ""}
                        <strong>${c.author}</strong>
                        <span class="pill-badge sky">${c.category || "שאלה על החומר"}</span>
                        <span class="pill-badge ${c.mode === "offline" ? "amber" : "emerald"}">
                            ${c.mode === "offline" ? "🏠 מהבית" : "⚡ בשיעור"}
                        </span>
                        ${c.resolved ? `<span class="pill-badge emerald">✓ נענה</span>` : ""}
                        <small style="color:#64748b;margin-right:6px;">${c.created_at}</small>
                    </div>
                    <div class="btn-row">
                        <button class="btn-modern-outline btn-xs ${likedClass}" onclick="upvoteComment('${c.comment_id}')">
                            ${likeLabel}
                        </button>
                        ${
                            isLecturer
                                ? `
                            <button class="btn-modern-outline btn-xs" onclick="pinComment('${c.comment_id}')">
                                ${c.pinned ? "בטל הצמדה" : "📌 הצמד"}
                            </button>
                            <button class="btn-modern-outline btn-xs" onclick="resolveComment('${c.comment_id}')">
                                ${c.resolved ? "פתח מחדש" : "✓ סמן כנענה"}
                            </button>
                        `
                                : ""
                        }
                    </div>
                </div>

                <p style="margin-top:10px;font-size:0.95rem;">${c.text}</p>

                ${
                    c.lecturer_reply
                        ? `<div class="qa-reply-box">
                            <strong>👨‍🏫 תשובת מרצה רשמית:</strong> ${c.lecturer_reply}
                           </div>`
                        : ""
                }

                ${
                    isLecturer
                        ? `<div class="inline-add-row" style="margin-top:10px;">
                            <input id="replyInput_${c.comment_id}" type="text" placeholder="כתוב תשובת מרצה רשמית לשאלה זו..." class="modern-input" style="padding:6px 10px;font-size:0.82rem;" />
                            <button class="btn-modern-primary btn-xs" onclick="submitLecturerReply('${c.comment_id}')">שלח תשובה</button>
                           </div>`
                        : ""
                }
            </div>
        `;
        })
        .join("");
}

async function submitComment() {
    const text = document.getElementById("commentText").value.trim();
    const category = document.getElementById("commentCategory").value;
    const isAnon = document.getElementById("commentAnon").checked;
    const mode = studentNetworkMode === "remote" ? "offline" : "live";

    if (!text) {
        showToast("נא להזין תוכן לשאלה", "error");
        return;
    }
    const res = await fetch("/api/comments", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser ? currentUser.email : "",
        },
        body: JSON.stringify({
            author: currentUser ? currentUser.full_name : "סטודנט",
            author_email: currentUser ? currentUser.email : "",
            category,
            text,
            is_anonymous: isAnon,
            mode,
        }),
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
    if (!currentUser) return;
    const res = await fetch("/api/comments/upvote", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser.email,
        },
        body: JSON.stringify({
            comment_id: commentId,
            voter_key: currentUser.email,
            strict: true,
        }),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
        showToast(data.error || "ניתן לסמן לייק פעם אחת בלבד לכל שאלה", "error");
        return;
    }
    currentAppState.comments = data.comments;
    renderComments(data.comments);
    showToast("הלייק שלך (+1) נרשם לשאלה זו!");
}

async function resolveComment(commentId) {
    const res = await fetch("/api/comments/resolve", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser ? currentUser.email : "",
        },
        body: JSON.stringify({ comment_id: commentId }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.comments = data.comments;
        renderComments(data.comments);
    }
}

async function pinComment(commentId) {
    const res = await fetch("/api/comments/resolve", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser ? currentUser.email : "",
        },
        body: JSON.stringify({ comment_id: commentId, toggle_pin: true }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.comments = data.comments;
        renderComments(data.comments);
    }
}

async function submitLecturerReply(commentId) {
    const input = document.getElementById(`replyInput_${commentId}`);
    if (!input || !input.value.trim()) return;
    const res = await fetch("/api/comments/resolve", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser ? currentUser.email : "",
        },
        body: JSON.stringify({
            comment_id: commentId,
            lecturer_reply: input.value.trim(),
        }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.comments = data.comments;
        renderComments(data.comments);
        showToast("תשובת המרצה פורסמה והשאלה סומנה כנענתה!");
    }
}

// =====================================================================
// 5. FEATURE 3: IN-APP KISS POLLS (1 VOTE PER LOGGED-IN USER EMAIL)
// =====================================================================

function renderPolls(poll) {
    const container = document.getElementById("activePollContainer");
    if (!poll) {
        container.innerHTML = `<p class="text-muted">אין סקר פעיל כרגע.</p>`;
        return;
    }

    const optionsHtml = poll.options
        .map((opt) => {
            const count = poll.votes[opt] || 0;
            const pct = poll.percentages[opt] || 0;
            const isMine = poll.my_choice === opt;
            return `
            <div class="poll-option-bar ${isMine ? "voted-mine" : ""}">
                <div class="form-row-between">
                    <strong>${opt} ${isMine ? `<span class="pill-badge emerald">הבחירה שלך ✓</span>` : ""}</strong>
                    <div>
                        <span style="margin-left:10px;font-weight:800;">${count} קולות (${pct}%)</span>
                        <button class="btn-modern-primary btn-xs" onclick="voteInPoll('${poll.poll_id}', '${opt.replace(/'/g, "\\'")}')">
                            ${poll.has_voted ? "הצבעת ✓" : "הצבע"}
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
        <h3 style="margin-bottom:4px;font-size:1.1rem;">${poll.question}</h3>
        <p class="text-muted" style="margin-bottom:14px;">סה"כ הצבעות: <strong>${poll.total_votes}</strong></p>
        ${optionsHtml}
    `;
}

async function launchPresetPoll(presetKey) {
    const res = await fetch("/api/polls", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser ? currentUser.email : "",
        },
        body: JSON.stringify({ preset_key: presetKey }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.active_poll = data.active_poll;
        renderPolls(data.active_poll);
        showToast("סקר מהיר חדש הופעל לכיתה!");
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
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser ? currentUser.email : "",
        },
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
    if (!currentUser) return;
    const res = await fetch("/api/polls/vote", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser.email,
        },
        body: JSON.stringify({
            poll_id: pollId,
            option,
            voter_key: currentUser.email,
        }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.active_poll = data.active_poll;
        renderPolls(data.active_poll);
        showToast(`הצבעתך ("${option}") נקלטה!`);
    } else {
        showToast(data.error || "כבר הצבעת בסקר זה", "error");
    }
}

// =====================================================================
// 6. FEATURE 4 & 5: VIDEO SUMMARY & HOMEWORK DEEP REVIEW
// =====================================================================

function renderSummaries(summaries) {
    const container = document.getElementById("summariesContainer");
    if (!summaries || !summaries.length) {
        container.innerHTML = `<p class="text-muted">טרם הופקו סיכומי שיעור.</p>`;
        return;
    }
    container.innerHTML = summaries
        .map(
            (s) => `
        <div class="summary-box">
            <div class="form-row-between">
                <h3>📌 ${s.title}</h3>
                <span class="pill-badge sky">${s.engine_used}</span>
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
            <td class="dir-ltr"><a href="${r.repo_url}" target="_blank" rel="noopener">${r.repo_url}</a></td>
            <td><span class="pill-badge sky">${r.oop_score}</span></td>
            <td><span class="pill-badge sky">${r.docs_score}</span></td>
            <td><span class="pill-badge sky">${r.tests_score}</span></td>
            <td><span class="pill-badge emerald">${r.overall_score}/100</span></td>
            <td>${strengthsHtml}${impHtml}</td>
        `;
        tbody.appendChild(tr);
    });
}

async function submitHomeworkReview() {
    const studentName =
        document.getElementById("hwStudentName").value.trim() ||
        (currentUser ? currentUser.full_name : "סטודנט");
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
