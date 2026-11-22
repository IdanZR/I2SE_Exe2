// I2SE Ex2 — Ariel University Academic Teaching Portal Client Logic

let currentUser = null;
let currentAppState = null;
let loginMode = "student";
let pinsVisible = true;
let selectedPinId = 1;
let currentWizardStep = 1;
let lecturerSubView = "photo"; // "photo" | "roster"
let commentFilter = "all";
let commentCategoryFilter = "all";
let commentSearchQuery = "";
let commentSortMode = "top"; // "top" | "newest"
let selectedComposerCategory = "שאלה על החומר";
let openReplyCommentId = null;
let qrHostOverride = "";
let pollTimer = null;

document.addEventListener("DOMContentLoaded", () => {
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
    }, 4500);
}

// =====================================================================
// 1. LOGIN SCREEN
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
            errBox.textContent = data.error || "שגיאה בהתחברות למערכת";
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

    document.getElementById("userFullNameLabel").textContent = currentUser.full_name;
    document.getElementById("userRolePill").textContent =
        currentUser.role === "lecturer" ? "מרצה" : "סטודנט";

    document.getElementById("closedStudentName").textContent =
        `${currentUser.full_name} (${currentUser.email})`;
    document.getElementById("wizStudentName").textContent = currentUser.full_name;
    document.getElementById("wizStudentEmail").textContent = currentUser.email;
    document.getElementById("step3StudentName").textContent =
        `${currentUser.full_name} (${currentUser.email})`;
    document.getElementById("hwStudentName").value = currentUser.full_name;

    currentWizardStep = 1;
    goToStudentStep(1);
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
    document.querySelectorAll(".student-only").forEach((el) => {
        el.classList.toggle("hidden", isLecturer);
    });
}

function switchTab(tabId) {
    document.querySelectorAll(".nav-item").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-tab") === tabId);
    });
    document.querySelectorAll(".tab-pane").forEach((panel) => {
        panel.classList.toggle("active", panel.id === tabId);
    });
}

function toggleLecturerGuideModal(show) {
    document.getElementById("lecturerGuideModal").classList.toggle("hidden", !show);
}

function switchLecturerSubView(view) {
    lecturerSubView = view;
    document.getElementById("lecSubTabPhotoBtn").classList.toggle("active", view === "photo");
    document.getElementById("lecSubTabRosterBtn").classList.toggle("active", view === "roster");
    document.getElementById("lecSubViewPhoto").classList.toggle("hidden", view !== "photo");
    document.getElementById("lecSubViewRoster").classList.toggle("hidden", view !== "roster");
}

// =====================================================================
// 2. STATE SYNC & AUTOMATIC NETWORK DISPLAY
// =====================================================================

async function refreshState() {
    if (!currentUser) return;
    try {
        const q = new URLSearchParams({ viewer_email: currentUser.email });
        if (qrHostOverride) q.set("qr_host", qrHostOverride);
        const res = await fetch(`/api/state?${q.toString()}`, {
            headers: { "X-User-Email": currentUser.email },
        });
        const data = await res.json();
        currentAppState = data;
        updatePassiveNetworkDisplay(data.is_classroom_network, data.client_ip);
        renderAll();
    } catch (err) {
        console.error("State sync error:", err);
    }
}

function changeQrHostMode(val) {
    qrHostOverride = val || "";
    refreshState();
}

function updatePassiveNetworkDisplay(isClassroomNet, clientIp) {
    const badge = document.getElementById("autoNetworkBadge");
    const textEl = document.getElementById("autoNetworkText");
    const dot = badge.querySelector(".net-led");
    const wizNet = document.getElementById("wizNetworkStatus");

    if (isClassroomNet) {
        dot.className = "net-led online";
        textEl.textContent = `רשת כיתתית (${clientIp})`;
        if (wizNet) {
            wizNet.className = "tag tag-green";
            wizNet.textContent = `מאומת ברשת הכיתה (${clientIp})`;
        }
    } else {
        dot.className = "net-led remote";
        textEl.textContent = `חיבור מרחוק (${clientIp})`;
        if (wizNet) {
            wizNet.className = "tag tag-red";
            wizNet.textContent = `רשת חיצונית (${clientIp}) — נדרש Hotspot כיתתי`;
        }
    }
}

function renderAll() {
    if (!currentAppState || !currentUser) return;
    renderAttendance(currentAppState.attendance);
    renderComments(currentAppState.comments);
    renderPolls(currentAppState.active_poll, currentAppState.polls || []);
    renderSummaries(currentAppState.summaries);
    renderHomework(currentAppState.homework_comparison);
}

// =====================================================================
// 3. FEATURE 1: STUDENT 3-STEP WIZARD, ZOOM PREVIEW & LECTURER VIEW
// =====================================================================

function goToStudentStep(step) {
    currentWizardStep = step;
    for (let s = 1; s <= 3; s++) {
        document.getElementById(`wizStepIndicator${s}`).classList.toggle("active", s === step);
        document.getElementById(`studentStep${s}`).classList.toggle("hidden", s !== step);
    }
    if (step === 2 || step === 3) {
        updateSelectedBoxUI();
    }
}

function renderAttendance(att) {
    if (!att) return;
    const isLecturer = currentUser.role === "lecturer";
    const isOpen = Boolean(att.is_open);

    document.getElementById("navAttendanceStatusDot").className =
        `status-led ${isOpen ? "open" : "closed"}`;
    document.getElementById("navCourseSubtitle").textContent = att.course_name;
    document.getElementById("wizCourseName").textContent = att.course_name;

    if (!isLecturer) {
        document.getElementById("studentClosedGateCard").classList.toggle("hidden", isOpen);
        document.getElementById("studentWizardCard").classList.toggle("hidden", !isOpen);
    }

    const kpiState = document.getElementById("kpiSessionState");
    const toggleBtn = document.getElementById("masterToggleOpenBtn");
    if (isOpen) {
        kpiState.className = "tag tag-green";
        kpiState.textContent = "פתוח לסטודנטים";
        toggleBtn.textContent = "סגירת רישום נוכחות";
    } else {
        kpiState.className = "tag tag-amber";
        kpiState.textContent = "סגור לסטודנטים";
        toggleBtn.textContent = "פתיחת רישום נוכחות";
    }

    document.getElementById("statRosterCount").textContent = att.roster.length;
    document.getElementById("statReportedCount").textContent = att.validation.reported_count;
    document.getElementById("subTabRosterCount").textContent = att.roster.length;
    document.getElementById("subTabReportedCount").textContent = att.validation.reported_count;
    document.getElementById("statPhotoCount").textContent =
        att.photo_headcount !== null ? att.photo_headcount : 0;
    document.getElementById("statValidationStatus").textContent = att.validation.status;
    document.getElementById("statValidationDetails").textContent = att.validation.details;

    document.getElementById("sessionIdText").textContent = att.session_id;
    document.getElementById("hotspotUrlText").textContent = att.qr_url;
    document.getElementById("qrSvgContainer").innerHTML = att.qr_svg;
    const qrAnchor = document.getElementById("qrLinkAnchor");
    if (qrAnchor) qrAnchor.href = att.qr_url;

    const stuImg = document.getElementById("studentPhotoImg");
    const lecImg = document.getElementById("lecturerPhotoImg");
    if (att.annotated_photo_b64) {
        if (stuImg.src !== att.annotated_photo_b64) {
            stuImg.onload = () => updateSelectedBoxUI();
            stuImg.src = att.annotated_photo_b64;
        }
        if (lecImg.src !== att.annotated_photo_b64) {
            lecImg.src = att.annotated_photo_b64;
        }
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

    const myCheckIn = checkedInMap[currentUser.full_name];
    document.getElementById("step3DoneNotice").classList.toggle("hidden", !myCheckIn);

    renderPhotoOverlays(att.detected_boxes || [], boxClaims);
    updateSelectedBoxUI();

    const tbody = document.getElementById("attendanceTableBody");
    tbody.innerHTML = "";
    att.roster.forEach((st) => {
        const chk = checkedInMap[st.name];
        const tr = document.createElement("tr");
        let statusHtml = `<span class="tag tag-amber">טרם דיווח</span>`;
        let boxText = "-";
        let ipText = "-";

        if (chk) {
            const owners = chk.claimed_box_id ? boxClaims[chk.claimed_box_id] || [] : [];
            if (owners.length > 1) {
                statusHtml = `<span class="tag tag-red">התנגשות מושב #${chk.claimed_box_id}</span>`;
            } else {
                statusHtml = `<span class="tag tag-green">נוכח מאומת</span>`;
            }
            boxText = chk.claimed_box_id ? `#${chk.claimed_box_id}` : "-";
            ipText = `<code>${chk.client_ip}</code>`;
        }

        tr.innerHTML = `
            <td>${st.student_id}</td>
            <td><strong>${st.name}</strong></td>
            <td class="dir-ltr">${st.email || "-"}</td>
            <td>${st.group}</td>
            <td>${statusHtml}</td>
            <td>${boxText}</td>
            <td class="dir-ltr">${ipText}</td>
        `;
        tbody.appendChild(tr);
    });
}

function renderPhotoOverlays(boxes, boxClaims) {
    const stuOverlay = document.getElementById("studentPinsOverlay");
    const lecOverlay = document.getElementById("lecturerPinsOverlay");
    if (!pinsVisible || !boxes.length) {
        stuOverlay.innerHTML = "";
        lecOverlay.innerHTML = "";
        return;
    }

    const stuImg = document.getElementById("studentPhotoImg");
    const natW = stuImg.naturalWidth || 2000;
    const natH = stuImg.naturalHeight || 1500;

    const buildOverlayHtml = (interactive) => {
        let html = "";
        boxes.forEach((b) => {
            const cxPct = (((b.x1 + b.x2) / 2) / natW) * 100;
            const cyPct = ((b.y1 + (b.y2 - b.y1) * 0.72) / natH) * 100;
            const owners = boxClaims[b.box_id] || [];
            const isSelected = interactive && Number(selectedPinId) === Number(b.box_id);

            if (isSelected) {
                const leftPct = (b.x1 / natW) * 100;
                const topPct = (b.y1 / natH) * 100;
                const widthPct = ((b.x2 - b.x1) / natW) * 100;
                const heightPct = ((b.y2 - b.y1) / natH) * 100;
                html += `<div class="person-selection-frame" style="left:${leftPct.toFixed(2)}%;top:${topPct.toFixed(2)}%;width:${widthPct.toFixed(2)}%;height:${heightPct.toFixed(2)}%;"></div>`;
            }

            let stateClass = "";
            let labelText = `${b.box_id}`;
            let tooltip = `מושב #${b.box_id} (${b.row_label || "כיתה"})`;

            if (owners.length > 1) {
                stateClass = "collision";
                labelText = `!${b.box_id}`;
                tooltip = `התנגשות מושב #${b.box_id}: ${owners.join(", ")}`;
            } else if (owners.length === 1) {
                stateClass = "claimed";
                labelText = `${owners[0].split(" ")[0]}`;
                tooltip = `מושב #${b.box_id} — ${owners[0]}`;
            }

            if (isSelected) {
                stateClass = "selected";
                tooltip = `בחירה נוכחית: מושב #${b.box_id} (${b.row_label || "כיתה"})`;
            }

            const clickAttr = interactive
                ? `onclick="selectPinFromPhoto(event, ${b.box_id})"`
                : "";

            html += `
                <button type="button" class="social-pin ${stateClass}"
                    style="left:${cxPct.toFixed(2)}%;top:${cyPct.toFixed(2)}%;"
                    ${clickAttr}>
                    <span>${labelText}</span>
                    <span class="pin-tooltip">${tooltip}</span>
                </button>
            `;
        });
        return html;
    };

    stuOverlay.innerHTML = buildOverlayHtml(true);
    lecOverlay.innerHTML = buildOverlayHtml(false);
}

function updateSelectedBoxUI() {
    if (!currentAppState || !currentAppState.attendance) return;
    const boxes = currentAppState.attendance.detected_boxes || [];
    const box = boxes.find((b) => Number(b.box_id) === Number(selectedPinId)) || boxes[0];
    if (!box) return;

    const labelStr = `מושב #${box.box_id} (${box.row_label || "כיתה"})`;
    document.getElementById("step2SelectedSeatLabel").textContent = labelStr;
    document.getElementById("step3SeatLabel").textContent = labelStr;

    drawPersonZoomCrop("selectedPersonZoomCanvas", box);
    drawPersonZoomCrop("step3ZoomCanvas", box);
}

function drawPersonZoomCrop(canvasId, box) {
    const canvas = document.getElementById(canvasId);
    const img = document.getElementById("studentPhotoImg");
    if (!canvas || !img || !img.complete || !img.naturalWidth) return;

    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const sx = Math.max(0, box.x1 - 12);
    const sy = Math.max(0, box.y1 - 12);
    const sw = Math.min(img.naturalWidth - sx, box.x2 - box.x1 + 24);
    const sh = Math.min(img.naturalHeight - sy, box.y2 - box.y1 + 24);

    if (sw > 0 && sh > 0) {
        ctx.drawImage(img, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
    }
}

function selectPinFromPhoto(event, boxId) {
    event.stopPropagation();
    selectedPinId = boxId;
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
        selectPinFromPhoto(event, closest.box_id);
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
        showToast(
            data.is_open
                ? "רישום הנוכחות נפתח לסטודנטים בכיתה."
                : "רישום הנוכחות נסגר."
        );
    }
}

async function submitStudentCheckIn() {
    const checkbox = document.getElementById("presentCheckbox");
    if (!checkbox.checked) {
        showToast("יש לאשר את הצהרת הנוכחות לפני השליחה.", "error");
        return;
    }

    const res = await fetch("/api/attendance/checkin", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser ? currentUser.email : "",
        },
        body: JSON.stringify({
            student_name: currentUser.full_name,
            student_email: currentUser.email,
            claimed_box_id: selectedPinId,
            network_mode: "auto",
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
        document.getElementById("step3DoneNotice").classList.remove("hidden");
        showToast(`נוכחותך אומתה ונרשמה בהצלחה (מושב #${selectedPinId}).`);
    }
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
        showToast(
            scenario === "match"
                ? "בוצעה הדמיית התאמה מלאה (36/36 סטודנטים)."
                : "בוצעה הדמיית התנגשות על מושב #5.",
            scenario === "match" ? "success" : "error"
        );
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
        showToast("נתוני הסשן אופסו.");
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
        showToast(`נטענה רשימת סטודנטים (${data.roster_count} רשומים).`);
    }
}

function uploadCustomRosterCSV(event) {
    const file = event.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async (e) => {
        const res = await fetch("/api/roster/upload", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                course_name: `קורס (${file.name})`,
                csv_text: e.target.result,
            }),
        });
        const data = await res.json();
        if (data.ok) {
            currentAppState.attendance = data.attendance;
            renderAttendance(data.attendance);
            showToast(`הועלתה רשימה מתוך ${file.name} (${data.roster_count} סטודנטים).`);
        } else {
            showToast(data.error || "שגיאה בטעינת הקובץ", "error");
        }
    };
    reader.readAsText(file, "UTF-8");
}

async function addDynamicStudent() {
    const nameInput = document.getElementById("newStudentName");
    const groupInput = document.getElementById("newStudentGroup");
    const name = nameInput.value.trim();
    if (!name) return;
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
        showToast(`הסטודנט/ית "${name}" נוסף/ה לרשימה.`);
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
        showToast(`התמונה עובדה (${data.photo_headcount} זוהו) ורישום הנוכחות נפתח.`);
    } else {
        showToast(data.error || "שגיאה בעיבוד התמונה", "error");
    }
}

// =====================================================================
// 4. FEATURE 2: EXECUTIVE CLASSROOM DISCUSSION FORUM (TAB 2)
// =====================================================================

function toggleQuestionComposer(forceState) {
    const card = document.getElementById("qaComposerCard");
    if (!card) return;
    const shouldOpen = typeof forceState === "boolean" ? forceState : card.classList.contains("hidden");
    card.classList.toggle("hidden", !shouldOpen);
    if (shouldOpen) {
        document.getElementById("commentText").focus();
    }
}

function selectComposerCategory(btnEl) {
    selectedComposerCategory = btnEl.getAttribute("data-cat") || "שאלה על החומר";
    document.querySelectorAll(".cat-chip").forEach((c) => {
        c.classList.toggle("active", c === btnEl);
    });
}

function setCommentFilter(filter) {
    commentFilter = filter;
    document.querySelectorAll(".seg-sm").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-filter") === filter);
    });
    if (currentAppState) renderComments(currentAppState.comments);
}

function setCommentCategoryFilter(cat) {
    commentCategoryFilter = cat || "all";
    if (currentAppState) renderComments(currentAppState.comments);
}

function setCommentSearch(query) {
    commentSearchQuery = (query || "").trim().toLowerCase();
    if (currentAppState) renderComments(currentAppState.comments);
}

function setCommentSort(mode) {
    commentSortMode = mode || "top";
    if (currentAppState) renderComments(currentAppState.comments);
}

function toggleReplyBox(commentId) {
    openReplyCommentId = openReplyCommentId === commentId ? null : commentId;
    if (currentAppState) renderComments(currentAppState.comments);
    if (openReplyCommentId) {
        const inp = document.getElementById(`replyInput_${commentId}`);
        if (inp) inp.focus();
    }
}

function getCategoryClass(cat) {
    if (cat === "הצעה לשיפור") return "suggestion";
    if (cat && cat.includes("טכנית")) return "technical";
    return "material";
}

function getAuthorInitials(name, isAnon) {
    if (isAnon) {
        return `<svg class="ico" style="width:13px;height:13px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`;
    }
    const parts = (name || "ס").trim().split(/\s+/);
    return parts.length >= 2 ? (parts[0][0] + parts[1][0]) : parts[0].slice(0, 2);
}

function renderComments(comments) {
    const container = document.getElementById("commentsListContainer");
    const list = comments || [];

    // Update live forum summary counters
    const totalCount = list.length;
    const resolvedCount = list.filter((c) => c.resolved).length;
    const openCount = totalCount - resolvedCount;
    const statTotal = document.getElementById("qaStatTotal");
    const statOpen = document.getElementById("qaStatOpen");
    const statResolved = document.getElementById("qaStatResolved");
    if (statTotal) statTotal.textContent = totalCount;
    if (statOpen) statOpen.textContent = openCount;
    if (statResolved) statResolved.textContent = resolvedCount;

    if (!list.length) {
        container.innerHTML = `<div class="empty-forum-state">טרם פורסמו שאלות בקורס זה. לחץ על "שאלה חדשה" כדי להתחיל דיון.</div>`;
        return;
    }

    const isLecturer = currentUser && currentUser.role === "lecturer";

    // Filter by status, category, and search query
    let filtered = list.filter((c) => {
        if (commentFilter === "open" && c.resolved) return false;
        if (commentFilter === "resolved" && !c.resolved) return false;
        if (commentCategoryFilter !== "all" && (c.category || "שאלה על החומר") !== commentCategoryFilter) {
            return false;
        }
        if (commentSearchQuery) {
            const hay = `${c.author} ${c.text} ${c.lecturer_reply || ""} ${c.category || ""}`.toLowerCase();
            if (!hay.includes(commentSearchQuery)) return false;
        }
        return true;
    });

    // Sort: Pinned always first, then either Top Upvotes or Newest
    filtered = [...filtered].sort((a, b) => {
        if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
        if (commentSortMode === "newest") {
            return (b.created_at || "").localeCompare(a.created_at || "") || b.comment_id.localeCompare(a.comment_id);
        }
        if (a.resolved !== b.resolved) return a.resolved ? 1 : -1;
        return (b.upvotes || 0) - (a.upvotes || 0);
    });

    if (!filtered.length) {
        container.innerHTML = `<div class="empty-forum-state">לא נמצאו שאלות התואמות את תנאי החיפוש או הסינון הנוכחיים.</div>`;
        return;
    }

    container.innerHTML = filtered
        .map((c) => {
            const votedClass = c.liked_by_me ? "voted" : "";
            const catClass = getCategoryClass(c.category);
            const avatarInner = getAuthorInitials(c.author, c.is_anonymous);
            const showReplyInput = isLecturer && openReplyCommentId === c.comment_id;

            return `
            <article class="discussion-card ${c.pinned ? "is-pinned" : ""} ${c.resolved ? "is-resolved" : ""}">
                <!-- Vertical Upvote Rail -->
                <button type="button" class="vote-rail ${votedClass}" onclick="toggleCommentLike('${c.comment_id}')" title="${c.liked_by_me ? "לחץ לביטול הדירוג" : "דרג שאלה זו"}">
                    <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polyline points="18 15 12 9 6 15"/></svg>
                    <span class="vote-count">${c.upvotes}</span>
                    <span class="vote-caption">${c.liked_by_me ? "מדורג" : "דירוג"}</span>
                </button>

                <!-- Main Thread Column -->
                <div class="discussion-main">
                    <div class="discussion-meta">
                        <div class="author-cluster">
                            <span class="author-avatar ${c.is_anonymous ? "anon" : ""}">${avatarInner}</span>
                            <span class="author-name">${c.author}</span>
                            <span class="dot-sep"></span>
                            <span class="post-time">${c.created_at}</span>
                        </div>
                        <div class="badge-cluster">
                            ${
                                c.pinned
                                    ? `<span class="pin-tag">
                                        <svg class="ico" style="width:12px;height:12px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="17" x2="12" y2="22"/><path d="M5 17h14v-1.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1v4.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24Z"/></svg>
                                        מוצמד
                                       </span>`
                                    : ""
                            }
                            <span class="cat-badge ${catClass}">${c.category || "שאלה על החומר"}</span>
                            ${c.resolved ? `<span class="tag tag-green">נענה</span>` : ""}
                        </div>
                    </div>

                    <div class="discussion-text">${c.text}</div>

                    ${
                        c.lecturer_reply
                            ? `<div class="official-answer">
                                <div class="answer-header">
                                    <svg class="ico" style="width:14px;height:14px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>
                                    <span>תשובת מרצה רשמית</span>
                                </div>
                                <div class="answer-text">${c.lecturer_reply}</div>
                               </div>`
                            : ""
                    }

                    ${
                        isLecturer
                            ? `<div class="discussion-actions">
                                <button type="button" class="action-link" onclick="toggleReplyBox('${c.comment_id}')">
                                    <svg class="ico" style="width:13px;height:13px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><polyline points="9 17 4 12 9 7"/><path d="M20 18v-2a4 4 0 0 0-4-4H4"/></svg>
                                    <span>${c.lecturer_reply ? "עריכת תשובת מרצה" : "הוספת תשובת מרצה"}</span>
                                </button>
                                <button type="button" class="action-link" onclick="pinComment('${c.comment_id}')">
                                    <span>${c.pinned ? "ביטול הצמדה" : "הצמד לראש הדיון"}</span>
                                </button>
                                <button type="button" class="action-link" onclick="resolveComment('${c.comment_id}')">
                                    <span>${c.resolved ? "סמן כפתוחה" : "סמן כנענתה"}</span>
                                </button>
                               </div>`
                            : ""
                    }

                    ${
                        showReplyInput
                            ? `<div class="reply-drawer">
                                <input id="replyInput_${c.comment_id}" type="text" value="${(c.lecturer_reply || "").replace(/"/g, "&quot;")}" placeholder="הקלד תשובה רשמית לכיתה..." class="input input-sm" style="flex:1;" onkeydown="if(event.key==='Enter') submitLecturerReply('${c.comment_id}')" />
                                <button type="button" class="btn btn-primary btn-sm" onclick="submitLecturerReply('${c.comment_id}')">פרסם תשובה</button>
                                <button type="button" class="btn btn-ghost btn-sm" onclick="toggleReplyBox('${c.comment_id}')">ביטול</button>
                               </div>`
                            : ""
                    }
                </div>
            </article>
        `;
        })
        .join("");
}

async function submitComment() {
    const text = document.getElementById("commentText").value.trim();
    const isAnon = document.getElementById("commentAnon").checked;

    if (!text) {
        showToast("נא להזין תוכן לפנייה לפני הפרסום.", "error");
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
            category: selectedComposerCategory,
            text,
            is_anonymous: isAnon,
            mode: "live",
        }),
    });
    const data = await res.json();
    if (data.ok) {
        document.getElementById("commentText").value = "";
        document.getElementById("commentAnon").checked = false;
        toggleQuestionComposer(false);
        currentAppState.comments = data.comments;
        renderComments(data.comments);
        showToast("הפנייה פורסמה בלוח הדיון.");
    }
}

async function toggleCommentLike(commentId) {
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
            strict: false,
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
        openReplyCommentId = null;
        currentAppState.comments = data.comments;
        renderComments(data.comments);
        showToast("תשובת המרצה פורסמה.");
    }
}

// =====================================================================
// 5. FEATURE 3: EXECUTIVE LIVE POLLS (SLIDO STYLE + HISTORY + UNVOTE)
// =====================================================================

function togglePollBuilder(forceState) {
    const card = document.getElementById("pollBuilderCard");
    if (!card) return;
    const shouldOpen = typeof forceState === "boolean" ? forceState : card.classList.contains("hidden");
    card.classList.toggle("hidden", !shouldOpen);
    if (shouldOpen) {
        document.getElementById("customPollQuestion").focus();
    }
}

function addPollOptionField() {
    const list = document.getElementById("pollOptionsBuilderList");
    if (!list) return;
    const idx = list.querySelectorAll(".poll-opt-input").length + 1;
    const inp = document.createElement("input");
    inp.type = "text";
    inp.className = "input input-sm poll-opt-input";
    inp.placeholder = `אפשרות ${idx}`;
    list.appendChild(inp);
    inp.focus();
}

function renderPolls(poll, allPolls = []) {
    const container = document.getElementById("activePollContainer");
    const cancelBtn = document.getElementById("cancelPollVoteBtn");
    const statVotes = document.getElementById("pollStatTotalVotes");
    const statTime = document.getElementById("pollStatCreatedAt");

    if (!poll) {
        container.innerHTML = `<div class="empty-forum-state">אין סקר פעיל כרגע בשיעור.</div>`;
        cancelBtn.classList.add("hidden");
        if (statVotes) statVotes.textContent = "0";
        return;
    }

    if (statVotes) statVotes.textContent = poll.total_votes;
    if (statTime) statTime.textContent = poll.created_at ? `נפתח בשעה ${poll.created_at}` : "מתעדכן בזמן אמת";
    cancelBtn.classList.toggle("hidden", !poll.has_voted);

    const maxVotes = Math.max(0, ...poll.options.map((o) => poll.votes[o] || 0));

    const optionsHtml = poll.options
        .map((opt) => {
            const count = poll.votes[opt] || 0;
            const pct = poll.percentages[opt] || 0;
            const isMine = poll.my_choice === opt;
            const isLeading = maxVotes > 0 && count === maxVotes;
            const safeOpt = opt.replace(/'/g, "\\'");

            return `
            <div class="poll-choice-card ${isMine ? "is-chosen" : ""} ${isLeading ? "is-leading" : ""}" onclick="voteInPoll('${poll.poll_id}', '${safeOpt}')">
                <div class="poll-choice-fill" style="width:${pct}%;"></div>
                <div class="poll-choice-content">
                    <div class="poll-choice-right">
                        <span class="poll-radio-circle">
                            ${
                                isMine
                                    ? `<svg class="ico" style="width:12px;height:12px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg>`
                                    : ""
                            }
                        </span>
                        <span class="poll-choice-label">${opt}</span>
                        ${isMine ? `<span class="tag tag-green">הבחירה שלך</span>` : ""}
                        ${!isMine && isLeading ? `<span class="meta-pill">מוביל</span>` : ""}
                    </div>
                    <div class="poll-choice-stats">
                        <span class="poll-pct">${pct}%</span>
                        <span class="poll-votes-num">(${count})</span>
                    </div>
                </div>
                <div class="poll-choice-bar-slim">
                    <div class="poll-choice-bar-inner" style="width:${pct}%;"></div>
                </div>
            </div>
        `;
        })
        .join("");

    container.innerHTML = `
        <div class="live-poll-question">${poll.question}</div>
        <div class="live-poll-hint">
            ${
                poll.has_voted
                    ? "הצבעתך נקלטה. ניתן ללחוץ על אפשרות אחרת לשינוי בחירה, או ללחוץ שוב על בחירתך לביטול."
                    : "לחץ על אחת האפשרויות כדי להצביע. התוצאות מתעדכנות בזמן אמת."
            }
        </div>
        <div class="poll-options-stack">${optionsHtml}</div>
        <div class="poll-card-footer">
            <span>מזהה סקר: <code>${poll.poll_id}</code></span>
            <span>הצבעה אחת לכל סטודנט מאומת</span>
        </div>
    `;

    // Render Past Polls History (excluding the active poll)
    const pastPolls = (allPolls || []).filter((p) => p.poll_id !== poll.poll_id);
    const historySec = document.getElementById("pollHistorySection");
    const historyList = document.getElementById("pollHistoryList");
    if (historySec && historyList) {
        if (!pastPolls.length) {
            historySec.classList.add("hidden");
        } else {
            historySec.classList.remove("hidden");
            historyList.innerHTML = pastPolls
                .map((p) => {
                    const topOpt = p.options.reduce(
                        (best, cur) => ((p.votes[cur] || 0) > (p.votes[best] || 0) ? cur : best),
                        p.options[0]
                    );
                    return `
                    <div class="poll-history-item">
                        <div>
                            <strong>${p.question}</strong>
                            <div class="card-sub">תוצאה מובילה: ${topOpt} (${p.percentages[topOpt] || 0}%)</div>
                        </div>
                        <span class="meta-pill">${p.total_votes} מצביעים</span>
                    </div>
                `;
                })
                .join("");
        }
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
        currentAppState.polls = data.polls || currentAppState.polls;
        renderPolls(data.active_poll, currentAppState.polls);
        if (!data.active_poll.has_voted) {
            showToast("הצבעתך בסקר בוטלה.");
        } else {
            showToast(`בחירתך ("${data.active_poll.my_choice}") נשמרה.`);
        }
    }
}

async function cancelMyPollVote() {
    if (!currentUser || !currentAppState || !currentAppState.active_poll) return;
    const pollId = currentAppState.active_poll.poll_id;
    const res = await fetch("/api/polls/vote", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-User-Email": currentUser.email,
        },
        body: JSON.stringify({
            poll_id: pollId,
            cancel: true,
            voter_key: currentUser.email,
        }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.active_poll = data.active_poll;
        currentAppState.polls = data.polls || currentAppState.polls;
        renderPolls(data.active_poll, currentAppState.polls);
        showToast("הצבעתך בסקר בוטלה.");
    }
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
        togglePollBuilder(false);
        currentAppState.active_poll = data.active_poll;
        currentAppState.polls = data.polls || [];
        renderPolls(data.active_poll, currentAppState.polls);
        showToast("הסקר החדש פורסם לכיתה.");
    }
}

async function launchCustomPoll() {
    const q = document.getElementById("customPollQuestion").value.trim();
    const optInputs = Array.from(document.querySelectorAll(".poll-opt-input"));
    const options = optInputs.map((i) => i.value.trim()).filter(Boolean);
    if (!q || options.length < 2) {
        showToast("נא להזין שאלה ולפחות 2 אפשרויות תשובה.", "error");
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
        document.getElementById("customPollQuestion").value = "";
        togglePollBuilder(false);
        currentAppState.active_poll = data.active_poll;
        currentAppState.polls = data.polls || [];
        renderPolls(data.active_poll, currentAppState.polls);
        showToast("הסקר פורסם לכיתה.");
    }
}

// =====================================================================
// 6. FEATURE 4 & 5: VIDEO SUMMARIES & HOMEWORK REVIEW
// =====================================================================

function renderSummaries(summaries) {
    const container = document.getElementById("summariesContainer");
    if (!summaries || !summaries.length) {
        container.innerHTML = `<p class="card-sub">טרם הופקו סיכומי הרצאות.</p>`;
        return;
    }
    container.innerHTML = summaries
        .map(
            (s) => `
        <div class="summary-block">
            <div class="row-between">
                <h3>${s.title}</h3>
                <span class="meta-pill">${s.engine_used}</span>
            </div>
            <p style="font-size:13px;margin:6px 0;color:#334155;">${s.overview}</p>
            <strong style="font-size:12.5px;">מושגי מפתח:</strong>
            <ul>${s.key_concepts.map((c) => `<li>${c}</li>`).join("")}</ul>
            <strong style="font-size:12.5px;">שאלות שעלו בהרצאה:</strong>
            <ul>${s.questions_raised.map((q) => `<li>${q}</li>`).join("")}</ul>
            <strong style="font-size:12.5px;">משימות להמשך:</strong>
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
            title: "הרצאה מוקלטת — תכנון ארכיטקטורה ו-KISS",
            use_sample_transcript: true,
        }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.summaries = data.summaries;
        renderSummaries(data.summaries);
        showToast("תמלול הדוגמה עובד לסיכום מובנה.");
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
        showToast("סיכום ההרצאה הופק בהצלחה.");
    }
}

function renderHomework(comp) {
    if (!comp) return;
    document.getElementById("homeworkInsightBanner").textContent = comp.comparison_insights;

    const tbody = document.getElementById("homeworkTableBody");
    tbody.innerHTML = "";
    (comp.ranked_reviews || []).forEach((r, idx) => {
        const tr = document.createElement("tr");
        const strengthsHtml = r.strengths.map((s) => `<div>— ${s}</div>`).join("");
        const impHtml = r.improvements
            .map((i) => `<div style="color:#64748b;">המלצה: ${i}</div>`)
            .join("");
        tr.innerHTML = `
            <td><strong>#${idx + 1}</strong></td>
            <td><strong>${r.student_name}</strong></td>
            <td class="dir-ltr"><a href="${r.repo_url}" target="_blank" rel="noopener">${r.repo_url}</a></td>
            <td>${r.oop_score}</td>
            <td>${r.docs_score}</td>
            <td>${r.tests_score}</td>
            <td><strong>${r.overall_score}/100</strong></td>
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
        showToast("נא להזין כתובת מאגר GitHub.", "error");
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
        showToast(`מאגר המטלה של ${studentName} נותח והושווה.`);
    }
}
