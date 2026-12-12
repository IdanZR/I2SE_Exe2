// I2SE Ex2 — Ariel University Academic Teaching Portal (Full Domain Logic & RBAC Client)

let currentUser = null;
let sessionToken = "";
let currentAppState = null;
let loginMode = "student";
let pinsVisible = true;
let selectedPinId = null;
let currentWizardStep = 1;
let studentPhotoZoom = 1;
let studentRowFilter = "all";
let lastSessionIdSeen = "";
let qrSessionId = "";
let qrSessionToken = "";
let lecturerSubView = "photo";
let commentFilter = "all";
let commentCategoryFilter = "all";
let commentSearchQuery = "";
let commentSortMode = "top";
let selectedComposerCategory = "שאלה על החומר";
let openReplyCommentId = null;
let editingCommentId = null;
let editingSummaryId = null;
let expandedSummaryIds = new Set();
let summarySearchQuery = "";
let homeworkSearchQuery = "";
let qrHostOverride = "";
let pendingHotspotTicket = "";
let localGatewayVerifyUrl = "";
let localGatewayOnline = false;
let pollTimer = null;

document.addEventListener("DOMContentLoaded", async () => {
    // Capture QR session binding & optional Option-3 Hotspot proof ticket from URL query parameters
    const urlParams = new URLSearchParams(window.location.search);
    const urlSid = (urlParams.get("session") || "").trim();
    const urlTok = (urlParams.get("token") || "").trim();
    const urlTicket = (urlParams.get("hotspot_ticket") || "").trim();
    if (urlSid || urlTok) {
        qrSessionId = urlSid;
        qrSessionToken = urlTok;
        sessionStorage.setItem("smartclass_qr_session", qrSessionId);
        sessionStorage.setItem("smartclass_qr_token", qrSessionToken);
    } else {
        qrSessionId = sessionStorage.getItem("smartclass_qr_session") || "";
        qrSessionToken = sessionStorage.getItem("smartclass_qr_token") || "";
    }
    if (urlTicket) {
        pendingHotspotTicket = urlTicket;
        sessionStorage.setItem("smartclass_hotspot_ticket", urlTicket);
        // Strip single-use ticket from the address bar immediately so it cannot be accidentally shared
        try {
            urlParams.delete("hotspot_ticket");
            const cleanQuery = urlParams.toString();
            const cleanUrl = `${window.location.pathname}${cleanQuery ? "?" + cleanQuery : ""}${window.location.hash}`;
            window.history.replaceState({}, "", cleanUrl);
        } catch (e) {}
    } else {
        pendingHotspotTicket = sessionStorage.getItem("smartclass_hotspot_ticket") || "";
    }

    const savedToken = sessionStorage.getItem("smartclass_token") || "";
    if (savedToken) {
        sessionToken = savedToken;
    }
    try {
        const res = await fetch("/api/auth/me", {
            headers: sessionToken ? { Authorization: `Bearer ${sessionToken}` } : {},
        });
        if (res.ok) {
            const data = await res.json();
            if (data.ok && data.user) {
                currentUser = data.user;
                enterPortal();
                return;
            }
        }
    } catch (e) {
        // Not logged in yet
    }
    sessionStorage.removeItem("smartclass_token");
    sessionToken = "";
});

function authHeaders(extra = {}) {
    const headers = { "Content-Type": "application/json", ...extra };
    if (sessionToken) {
        headers["Authorization"] = `Bearer ${sessionToken}`;
    }
    return headers;
}

function showToast(message, type = "success") {
    const box = document.getElementById("toastBox");
    if (!box) return;
    box.textContent = message;
    box.className = `toast ${type}`;
    setTimeout(() => {
        box.className = "toast hidden";
    }, 4200);
}

// =====================================================================
// 1. LOGIN & SESSION MANAGEMENT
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
        sessionToken = data.session_token || "";
        if (sessionToken) {
            sessionStorage.setItem("smartclass_token", sessionToken);
        }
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
    const accName = document.getElementById("accountMenuName");
    const accEmail = document.getElementById("accountMenuEmail");
    if (accName) accName.textContent = currentUser.full_name;
    if (accEmail) accEmail.textContent = currentUser.email;

    document.getElementById("closedStudentName").textContent =
        `${currentUser.full_name} (${currentUser.email})`;
    document.getElementById("wizStudentName").textContent = currentUser.full_name;
    document.getElementById("wizStudentEmail").textContent = currentUser.email;
    document.getElementById("step3StudentName").textContent =
        `${currentUser.full_name} (${currentUser.email})`;
    document.getElementById("hwStudentName").value = currentUser.full_name;

    // Ensure collapsible creation drawers always start closed on entry
    ["qaComposerCard", "pollBuilderCard", "summaryGeneratorCard", "hwSubmitCard"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.classList.add("hidden");
    });

    currentWizardStep = 1;
    goToStudentStep(1);
    applyRoleVisibility();
    if (pendingHotspotTicket) {
        redeemPendingHotspotTicket().then(() => refreshState());
    } else {
        refreshState();
    }

    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(refreshState, 4000);
}

async function redeemPendingHotspotTicket() {
    if (!pendingHotspotTicket || !currentUser) return;
    const ticketToRedeem = pendingHotspotTicket;
    pendingHotspotTicket = "";
    sessionStorage.removeItem("smartclass_hotspot_ticket");
    try {
        const res = await fetch("/api/attendance/redeem_hotspot_ticket", {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ hotspot_ticket: ticketToRedeem }),
        });
        const data = await res.json();
        if (res.ok && data.ok) {
            showToast(`אומתת בהצלחה דרך ה-Hotspot הכיתתי (${data.hotspot_ip})! ניתן לסמן מושב.`);
        } else if (data && data.error) {
            showToast(data.error, "error");
        }
    } catch (err) {
        console.error("Hotspot ticket redemption error:", err);
    }
}

function toggleGatewaySetupModal(show) {
    const modal = document.getElementById("gatewaySetupModal");
    if (!modal) return;
    modal.classList.toggle("hidden", !show);
}

async function downloadHotspotActivator() {
    try {
        const res = await fetch("/api/gateway/download", {
            method: "GET",
            headers: sessionToken ? { Authorization: `Bearer ${sessionToken}` } : {},
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            showToast(err.error || "לא ניתן להוריד את מפעיל הנוכחות.", "error");
            return;
        }
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "SmartClass_Hotspot.bat";
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 4000);
        showToast("מפעיל הנוכחות הורד בהצלחה! לחץ עליו לחיצה כפולה להפעלה — הכפתור ייפתח אוטומטית.");
    } catch (e) {
        showToast("שגיאה בהורדת מפעיל הנוכחות.", "error");
    }
}

async function probeLocalGateway(showFeedback = false) {
    const badge = document.getElementById("gatewayStatusBadge");
    const detail = document.getElementById("gatewayStatusDetail");
    const shutBtn = document.getElementById("shutdownGatewayBtn");
    const dlBtn = document.getElementById("gatewayDownloadBtn");
    const prevOnline = localGatewayOnline;
    try {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 1400);
        const res = await fetch("http://127.0.0.1:8765/status", {
            method: "GET",
            signal: controller.signal,
        });
        clearTimeout(timer);
        if (res.ok) {
            const info = await res.json();
            localGatewayOnline = Boolean(info.gateway_online);
            localGatewayVerifyUrl = info.gateway_verify_url || "";
            if (badge) {
                badge.className = "tag tag-green";
                badge.textContent = "מפעיל הנוכחות פעיל ומחובר";
            }
            if (detail) {
                detail.textContent = info.hotspot_active
                    ? "רשת ה-Hotspot במחשב זוהתה — ניתן לפתוח כעת רישום נוכחות ולהקרין QR לכיתה."
                    : "מפעיל הנוכחות פועל — ודא שנקודה חמה ניידת (Mobile Hotspot) דלוקה בהגדרות Windows.";
            }
            if (shutBtn) {
                shutBtn.disabled = false;
                shutBtn.classList.remove("hidden");
            }
            if (dlBtn) {
                dlBtn.classList.remove("btn-primary");
                dlBtn.classList.add("btn-secondary");
            }
            if (prevOnline !== localGatewayOnline && currentAppState && currentAppState.attendance) {
                renderAttendance(currentAppState.attendance);
            }
            if (showFeedback) {
                showToast("מפעיל הנוכחות פעיל ומחובר! כעת ניתן לפתוח רישום נוכחות.");
                refreshState();
            }
            return true;
        }
    } catch (e) {
        // Local activator is not running on this machine
    }
    localGatewayOnline = false;
    localGatewayVerifyUrl = "";
    if (badge) {
        badge.className = "tag tag-amber";
        badge.textContent = "מפעיל הנוכחות אינו פועל במחשב זה";
    }
    if (detail) {
        detail.textContent = "פתיחת רישום הנוכחות נעולה עד להפעלת מפעיל הנוכחות במחשב (כדי לוודא חיבור ל-Hotspot שלך בלבד).";
    }
    if (shutBtn) {
        shutBtn.disabled = true;
        shutBtn.classList.add("hidden");
    }
    if (dlBtn) {
        dlBtn.classList.add("btn-primary");
        dlBtn.classList.remove("btn-secondary");
    }
    if (prevOnline !== localGatewayOnline && currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
    if (showFeedback) {
        showToast("מפעיל הנוכחות טרם זוהה במחשב. הורד והפעל אותו תחילה (ראה מדריך התקנה).", "error");
    }
    return false;
}

async function closeAttendanceAndShutdownGateway() {
    if (!confirm("לסגור את סבב הנוכחות ולכבות את מפעיל הנוכחות במחשב? (האתר ימשיך לפעול 24/7 לשאר פעילויות הקורס)")) {
        return;
    }
    try {
        await fetch("/api/attendance/toggle", {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ is_open: false }),
        });
    } catch (e) {}

    let shutOk = false;
    try {
        const res = await fetch("http://127.0.0.1:8765/shutdown", { method: "POST" });
        shutOk = res.ok;
    } catch (e) {}

    localGatewayOnline = false;
    localGatewayVerifyUrl = "";
    const badge = document.getElementById("gatewayStatusBadge");
    const detail = document.getElementById("gatewayStatusDetail");
    const shutBtn = document.getElementById("shutdownGatewayBtn");
    const dlBtn = document.getElementById("gatewayDownloadBtn");
    if (badge) {
        badge.className = "tag tag-amber";
        badge.textContent = "מפעיל הנוכחות כובה";
    }
    if (detail) {
        detail.textContent = "סבב הנוכחות נסגר ומפעיל הנוכחות כובה. האתר ממשיך לפעול 24/7 לדיון, סקרים, סיכומים ומטלות.";
    }
    if (shutBtn) {
        shutBtn.disabled = true;
        shutBtn.classList.add("hidden");
    }
    if (dlBtn) {
        dlBtn.classList.add("btn-primary");
        dlBtn.classList.remove("btn-secondary");
    }
    showToast(
        shutOk
            ? "הנוכחות נסגרה ומפעיל הנוכחות כובה בהצלחה. האתר נשאר פתוח 24/7 מהבית."
            : "הנוכחות נסגרה (מפעיל הנוכחות כבר היה כבוי)."
    );
    refreshState();
}

async function handleLogout() {
    try {
        await fetch("/api/auth/logout", { method: "POST", headers: authHeaders() });
    } catch (e) {}
    const accDet = document.getElementById("accountMenuDetails");
    if (accDet) accDet.removeAttribute("open");
    const quickDet = document.querySelector(".quick-access-details");
    if (quickDet) quickDet.removeAttribute("open");
    const passEl = document.getElementById("loginPasscode");
    if (passEl) passEl.value = "";
    const errEl = document.getElementById("loginErrorBox");
    if (errEl) errEl.classList.add("hidden");
    currentUser = null;
    sessionToken = "";
    sessionStorage.removeItem("smartclass_token");
    if (pollTimer) clearInterval(pollTimer);
    document.getElementById("appShell").classList.add("hidden");
    document.getElementById("loginScreen").classList.remove("hidden");
}

function applyRoleVisibility() {
    // Use .role-hidden (never .hidden) so collapsible drawers stay closed until explicitly opened!
    const isLecturer = currentUser && currentUser.role === "lecturer";
    document.querySelectorAll(".lecturer-only").forEach((el) => {
        el.classList.toggle("role-hidden", !isLecturer);
    });
    document.querySelectorAll(".student-only").forEach((el) => {
        el.classList.toggle("role-hidden", isLecturer);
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

function toggleProjectorModal(show) {
    const modal = document.getElementById("projectorQrModal");
    if (!modal) return;
    modal.classList.toggle("hidden", !show);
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
    if (editingCommentId || editingSummaryId || openReplyCommentId) return;
    if (document.querySelector(".card-actions-menu[open]")) return;

    try {
        if (
            currentUser.role === "lecturer" &&
            currentAppState &&
            currentAppState.access_surface === "gateway_cloud"
        ) {
            await probeLocalGateway(false);
        }
        const q = new URLSearchParams();
        if (qrHostOverride) q.set("qr_host", qrHostOverride);
        if (localGatewayVerifyUrl) q.set("gateway_url", localGatewayVerifyUrl);
        const queryStr = q.toString() ? `?${q.toString()}` : "";
        const res = await fetch(`/api/state${queryStr}`, {
            headers: authHeaders(),
        });
        if (res.status === 401) {
            handleLogout();
            return;
        }
        const data = await res.json();
        const firstGatewayDetect =
            currentUser.role === "lecturer" &&
            data.access_surface === "gateway_cloud" &&
            (!currentAppState || currentAppState.access_surface !== "gateway_cloud");
        currentAppState = data;
        const gwBar = document.getElementById("lecturerGatewayBar");
        if (gwBar) {
            gwBar.classList.toggle("hidden", data.access_surface !== "gateway_cloud" || currentUser.role !== "lecturer");
        }
        if (firstGatewayDetect) {
            probeLocalGateway(false);
        }
        updatePassiveNetworkDisplay(data.is_classroom_network, data.client_ip, data.access_surface);
        renderAll();
    } catch (err) {
        console.error("State sync error:", err);
    }
}

function changeQrHostMode(val) {
    qrHostOverride = val || "";
    refreshState();
}

function updatePassiveNetworkDisplay(isClassroomNet, clientIp, accessSurface) {
    const badge = document.getElementById("autoNetworkBadge");
    const textEl = document.getElementById("autoNetworkText");
    const dot = badge ? badge.querySelector(".net-led") : null;
    const wizNet = document.getElementById("wizNetworkStatus");

    if (accessSurface === "public") {
        if (dot) dot.className = "net-led remote";
        if (textEl) textEl.textContent = "גישה ציבורית (מהבית / סלולר)";
        if (wizNet) {
            wizNet.className = "tag tag-amber";
            wizNet.textContent = "גישה ציבורית — לסימון נוכחות יש להתחבר ל־Hotspot בכיתה";
        }
        return;
    }

    if (isClassroomNet) {
        if (dot) dot.className = "net-led online";
        if (textEl) textEl.textContent = `רשת כיתתית (${clientIp})`;
        if (wizNet) {
            wizNet.className = "tag tag-green";
            wizNet.textContent = `מאומת ברשת הכיתה (${clientIp})`;
        }
    } else {
        if (dot) dot.className = "net-led remote";
        if (textEl) textEl.textContent = `חיבור מרחוק (${clientIp})`;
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
    renderAiStatus(currentAppState.ai_status);
}

function renderAiStatus(aiStatus) {
    const tag = document.getElementById("aiKeyStatusTag");
    const clearBtn = document.getElementById("clearGeminiKeyBtn");
    if (!tag) return;
    const isOn = Boolean(aiStatus && aiStatus.gemini_configured);
    if (isOn) {
        tag.className = "tag tag-green";
        const masked = aiStatus.gemini_masked ? ` (${aiStatus.gemini_masked})` : "";
        tag.textContent = `Gemini 2.5 Flash פעיל${masked}`;
        if (clearBtn) clearBtn.classList.remove("hidden");
    } else {
        tag.className = "tag tag-amber";
        tag.textContent = "מנוע סטטי (ניתן להוסיף מפתח Gemini)";
        if (clearBtn) clearBtn.classList.add("hidden");
    }
}

async function saveAiApiConfig(event) {
    if (event) event.preventDefault();
    const input = document.getElementById("geminiApiKeyInput");
    const ghInput = document.getElementById("githubTokenInput");
    const key = (input ? input.value : "").trim();
    const ghTok = (ghInput ? ghInput.value : "").trim();
    if (!key && !ghTok) {
        showToast("יש להדביק מפתח Gemini API (או GitHub Token) לפני השמירה.", "error");
        return;
    }
    const payload = {};
    if (key) payload.gemini_api_key = key;
    if (ghTok) payload.github_token = ghTok;
    const res = await fetch("/api/ai/config", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (res.ok && data.ok) {
        if (input) input.value = "";
        if (ghInput) ghInput.value = "";
        if (currentAppState) currentAppState.ai_status = data.ai_status;
        renderAiStatus(data.ai_status);
        showToast("הגדרות ה-API נשמרו והופעלו מיד! כעת ניתן ללחוץ 'ניתוח מחדש' או לבדוק מאגר.");
    } else {
        showToast(data.error || "שגיאה בשמירת המפתח.", "error");
    }
}

async function clearGeminiApiKey() {
    if (!confirm("להסיר את מפתח ה-Gemini AI מהשרת ולחזור למנוע הסטטי?")) return;
    const res = await fetch("/api/ai/config", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ clear_gemini_key: true }),
    });
    const data = await res.json();
    if (res.ok && data.ok) {
        if (currentAppState) currentAppState.ai_status = data.ai_status;
        renderAiStatus(data.ai_status);
        showToast("מפתח Gemini הוסר — המערכת חזרה למנוע הניתוח הסטטי.");
    }
}

// =====================================================================
// 3. MODULE 1: ATTENDANCE & DYNAMIC ROSTER (FULL LECTURER & STUDENT CRUD)
// =====================================================================

function goToStudentStep(step) {
    if (step === 3 && !selectedPinId) {
        showToast("יש לבחור במפורש את המושב שלך בתמונת הכיתה לפני המעבר לשלב האישור.", "error");
        step = 2;
    }
    currentWizardStep = step;
    for (let s = 1; s <= 3; s++) {
        document.getElementById(`wizStepIndicator${s}`).classList.toggle("active", s === step);
        document.getElementById(`studentStep${s}`).classList.toggle("hidden", s !== step);
    }
    if (step === 2 || step === 3) {
        updateSelectedBoxUI();
    }
}

function setStudentPhotoZoom(scale) {
    studentPhotoZoom = scale || 1;
    const inner = document.getElementById("studentPhotoZoomInner");
    if (inner) {
        inner.style.width = `${Math.round(studentPhotoZoom * 100)}%`;
    }
    [
        ["zoomBtn100", 1],
        ["zoomBtn175", 1.75],
        ["zoomBtn250", 2.5],
    ].forEach(([id, val]) => {
        const btn = document.getElementById(id);
        if (btn) btn.classList.toggle("active", Math.abs(studentPhotoZoom - val) < 0.01);
    });
}

function setStudentRowFilter(rowLabel) {
    studentRowFilter = rowLabel || "all";
    if (currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
}

function selectPinFromDropdown(val) {
    selectedPinId = val ? Number(val) : null;
    if (currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
}

function applyManualQrToken() {
    const inp = document.getElementById("manualQrTokenInput");
    const tok = (inp ? inp.value : "").trim().toUpperCase();
    if (!tok) {
        showToast("נא להזין את קוד האימות המוצג על מסך המרצה.", "error");
        return;
    }
    const activeSid = currentAppState && currentAppState.attendance ? currentAppState.attendance.session_id : "";
    qrSessionId = activeSid;
    qrSessionToken = tok;
    sessionStorage.setItem("smartclass_qr_session", qrSessionId);
    sessionStorage.setItem("smartclass_qr_token", qrSessionToken);
    if (currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
    showToast("קוד הסבב נשמר — ניתן להמשיך לבחירת מושב ואישור.");
}

function renderAttendance(att) {
    if (!att) return;
    const isPublicSurface = Boolean(
        (currentAppState && currentAppState.access_surface === "public") ||
        att.attendance_blocked_public
    );
    const pubNotice = document.getElementById("publicAttendanceNotice");
    const lecWrap = document.getElementById("lecturerAttendanceContainer");
    const stuWrap = document.getElementById("studentAttendanceContainer");

    if (pubNotice) pubNotice.classList.toggle("hidden", !isPublicSurface);
    if (lecWrap) lecWrap.classList.toggle("surface-blocked", isPublicSurface);
    if (stuWrap) stuWrap.classList.toggle("surface-blocked", isPublicSurface);

    if (isPublicSurface) {
        document.getElementById("navAttendanceStatusDot").className = "status-led closed";
        document.getElementById("navCourseSubtitle").textContent = att.course_name || "פורטל הקורס";
        const pubText = document.getElementById("publicAttendanceNoticeText");
        if (pubText && att.public_notice) {
            pubText.textContent = att.public_notice;
        }
        return;
    }

    const isLecturer = currentUser.role === "lecturer";
    const isOpen = Boolean(att.is_open);

    document.getElementById("navAttendanceStatusDot").className =
        `status-led ${isOpen ? "open" : "closed"}`;
    document.getElementById("navCourseSubtitle").textContent = att.course_name;
    document.getElementById("wizCourseName").textContent = att.course_name;

    const stuImg = document.getElementById("studentPhotoImg");
    const lecImg = document.getElementById("lecturerPhotoImg");
    const photoUrl = att.photo_url || "";

    if (!isLecturer) {
        // Privacy-preserving student projection (no full roster or other students' PII)
        const myCheckIn = att.my_check_in || null;
        const myCollision = Boolean(att.my_collision);
        const closedCard = document.getElementById("studentClosedGateCard");
        const wizardCard = document.getElementById("studentWizardCard");
        closedCard.classList.toggle("hidden", isOpen);
        wizardCard.classList.toggle("hidden", !isOpen);

        // Reset seat selection if the lecturer started a new session
        if (att.session_id && att.session_id !== lastSessionIdSeen) {
            lastSessionIdSeen = att.session_id;
            selectedPinId = myCheckIn && myCheckIn.claimed_box_id ? Number(myCheckIn.claimed_box_id) : null;
            studentRowFilter = "all";
        } else if (myCheckIn && myCheckIn.claimed_box_id && !selectedPinId) {
            selectedPinId = Number(myCheckIn.claimed_box_id);
        }

        // Detect expired or missing QR link/code
        const qrMismatch = Boolean(qrSessionId && att.session_id && qrSessionId !== att.session_id);
        const qrMissing = Boolean(att.require_qr_token && (!qrSessionId || !qrSessionToken));
        const qrBanner = document.getElementById("qrExpiredBanner");
        if (qrBanner) {
            qrBanner.classList.toggle("hidden", !qrMismatch);
            if (qrMismatch) {
                document.getElementById("qrExpiredBannerText").textContent =
                    `קישור ה-QR שפתחת (${qrSessionId}) שייך לסבב נוכחות קודם שפג תוקפו! יש לסרוק את קוד ה-QR החדש על המסך (${att.session_id}).`;
            }
        }
        const qrTag = document.getElementById("wizQrStatusTag");
        const manualQrBox = document.getElementById("manualQrCodeBox");
        if (qrTag && manualQrBox) {
            if (qrMismatch) {
                qrTag.className = "tag tag-red";
                qrTag.textContent = `פג תוקף (${qrSessionId}) — סרוק QR חדש`;
                manualQrBox.classList.remove("hidden");
            } else if (qrMissing) {
                qrTag.className = "tag tag-amber";
                qrTag.textContent = "נדרשת סריקת QR או הזנת קוד סבב מהמסך";
                manualQrBox.classList.remove("hidden");
            } else {
                qrTag.className = "tag tag-green";
                qrTag.textContent = `מאומת לסבב ${att.session_id}`;
                manualQrBox.classList.add("hidden");
            }
        }
        const notInRosterBox = document.getElementById("notInRosterWarning");
        if (notInRosterBox) {
            notInRosterBox.classList.toggle("hidden", att.in_roster !== false);
        }

        if (!isOpen && myCheckIn) {
            if (myCollision) {
                closedCard.querySelector("h2").textContent = "סבב הנוכחות נסגר — קיימת התנגשות מושב לבדיקת מרצה";
                closedCard.querySelector("p").textContent =
                    `מושב #${myCheckIn.claimed_box_id} סומן ע"י יותר מסטודנט אחד. הנוכחות ממתינה לאימות המרצה.`;
            } else {
                closedCard.querySelector("h2").textContent = "סבב הנוכחות נסגר — נוכחותך מאושרת";
                closedCard.querySelector("p").textContent =
                    `דיווח הנוכחות שלך נקלט ואומת במושב #${myCheckIn.claimed_box_id || "-"} (${myCheckIn.timestamp}).`;
            }
        } else if (!isOpen) {
            closedCard.querySelector("h2").textContent = 'ממתין לפתיחת רישום הנוכחות ע"י המרצה';
            closedCard.querySelector("p").textContent =
                "רישום הנוכחות נפתח בזמן אמת במהלך ההרצאה לאחר העלאת תמונת הכיתה. הדף מתעדכן אוטומטית.";
        }

        if (photoUrl && stuImg.getAttribute("data-src") !== photoUrl) {
            stuImg.setAttribute("data-src", photoUrl);
            stuImg.onload = () => {
                if (currentAppState && currentAppState.attendance) {
                    renderAttendance(currentAppState.attendance);
                }
            };
            stuImg.src = photoUrl;
        }

        const doneNotice = document.getElementById("step3DoneNotice");
        const doneText = document.getElementById("step3DoneNoticeText");
        doneNotice.classList.toggle("hidden", !myCheckIn);
        if (myCheckIn && doneText) {
            doneNotice.classList.toggle("danger", myCollision);
            doneNotice.classList.toggle("success", !myCollision);
            doneText.textContent = myCollision
                ? `שימו לב: קיימת התנגשות על מושב #${myCheckIn.claimed_box_id} (יותר מסטודנט אחד בחר בו). ניתן להחליף מושב או להמתין לבדיקת מרצה.`
                : `דיווח הנוכחות שלך נקלט ואומת בהצלחה (מושב #${myCheckIn.claimed_box_id || "-"}).`;
        }

        // Build anonymous box claims map for student overlay
        const anonClaims = {};
        const occ = att.occupied_box_counts || {};
        Object.keys(occ).forEach((boxKey) => {
            const cnt = occ[boxKey];
            const isMine = myCheckIn && Number(myCheckIn.claimed_box_id) === Number(boxKey);
            if (cnt > 1) {
                anonClaims[boxKey] = ["התנגשות", "סטודנט נוסף"];
            } else if (isMine) {
                anonClaims[boxKey] = [currentUser.full_name];
            } else if (cnt === 1) {
                anonClaims[boxKey] = ["תפוס"];
            }
        });

        renderRowFilterAndSeatDropdown(att.detected_boxes || []);
        renderPhotoOverlays(att.detected_boxes || [], anonClaims, att.photo_width, att.photo_height);
        updateSelectedBoxUI(qrMismatch);
        return;
    }

    // Full Lecturer View
    const checkedInMap = {};
    const boxClaims = {};
    (att.check_ins || []).forEach((c) => {
        checkedInMap[c.student_id] = c;
        if (c.claimed_box_id) {
            if (!boxClaims[c.claimed_box_id]) boxClaims[c.claimed_box_id] = [];
            boxClaims[c.claimed_box_id].push(c.student_name);
        }
    });

    const kpiState = document.getElementById("kpiSessionState");
    const toggleBtn = document.getElementById("masterToggleOpenBtn");
    const projBtn = document.getElementById("projectorOpenBtn");
    const needsGateway = Boolean(
        currentAppState &&
        currentAppState.access_surface === "gateway_cloud" &&
        !localGatewayOnline
    );

    if (isOpen) {
        kpiState.className = "tag tag-green";
        kpiState.textContent = "פתוח לסטודנטים";
        toggleBtn.textContent = "סגירת רישום נוכחות";
        toggleBtn.disabled = false;
        toggleBtn.title = "";
        if (projBtn) projBtn.disabled = false;
    } else if (needsGateway) {
        kpiState.className = "tag tag-amber";
        kpiState.textContent = "נעול — נדרש מפעיל נוכחות";
        toggleBtn.textContent = "פתיחת רישום נוכחות";
        toggleBtn.disabled = true;
        toggleBtn.title = "יש להוריד ולהפעיל תחילה את מפעיל הנוכחות במחשב";
        if (projBtn) projBtn.disabled = true;
    } else {
        kpiState.className = "tag tag-amber";
        kpiState.textContent = "סגור לסטודנטים";
        toggleBtn.textContent = "פתיחת רישום נוכחות";
        toggleBtn.disabled = false;
        toggleBtn.title = "";
        if (projBtn) projBtn.disabled = false;
    }

    const rosterList = att.roster || [];
    document.getElementById("statRosterCount").textContent = rosterList.length;
    document.getElementById("statReportedCount").textContent = att.validation.reported_count;
    document.getElementById("subTabRosterCount").textContent = rosterList.length;
    document.getElementById("subTabReportedCount").textContent = att.validation.reported_count;
    document.getElementById("statPhotoCount").textContent =
        att.photo_headcount !== null ? att.photo_headcount : 0;
    document.getElementById("statValidationStatus").textContent = att.validation.status;
    document.getElementById("statValidationDetails").textContent = att.validation.details;

    document.getElementById("sessionIdText").textContent = att.session_id;
    const tokEl = document.getElementById("sessionTokenText");
    if (tokEl) tokEl.textContent = att.session_token || "-";
    const simBlock = document.getElementById("demoSimSidebarBlock");
    if (simBlock && currentAppState) {
        simBlock.classList.toggle("hidden", currentAppState.demo_mode === false);
    }
    document.getElementById("hotspotUrlText").textContent = att.qr_url;
    document.getElementById("qrSvgContainer").innerHTML = att.qr_svg;
    const qrAnchor = document.getElementById("qrLinkAnchor");
    if (qrAnchor) qrAnchor.href = att.qr_url;

    // Sync Projector Full-Screen QR Modal live
    const projQr = document.getElementById("projectorQrSvg");
    if (projQr) projQr.innerHTML = att.qr_svg;
    const projTitle = document.getElementById("projectorCourseTitle");
    if (projTitle) projTitle.textContent = att.course_name;
    const projCount = document.getElementById("projectorCountValue");
    if (projCount) projCount.textContent = `${att.validation.reported_count} / ${att.photo_headcount !== null ? att.photo_headcount : 0}`;
    const projTok = document.getElementById("projectorTokenValue");
    if (projTok) projTok.textContent = att.session_token || "-";
    const projStatus = document.getElementById("projectorStatusTag");
    if (projStatus) {
        projStatus.className = isOpen ? "tag tag-green" : "tag tag-amber";
        projStatus.textContent = isOpen ? "פתוח לדיווח נוכחות" : "סגור לדיווח";
    }

    if (photoUrl) {
        if (lecImg.getAttribute("data-src") !== photoUrl) {
            lecImg.setAttribute("data-src", photoUrl);
            lecImg.onload = () => {
                if (currentAppState && currentAppState.attendance) {
                    renderAttendance(currentAppState.attendance);
                }
            };
            lecImg.src = photoUrl;
        }
    } else {
        lecImg.removeAttribute("data-src");
        lecImg.removeAttribute("src");
    }

    renderPhotoOverlays(att.detected_boxes || [], boxClaims, att.photo_width, att.photo_height);

    const tbody = document.getElementById("attendanceTableBody");
    tbody.innerHTML = "";

    const searchInput = document.getElementById("rosterSearchInput");
    const statusFilterEl = document.getElementById("rosterStatusFilter");
    const countNote = document.getElementById("rosterFilteredCount");
    const qStr = (searchInput ? searchInput.value : "").trim().toLowerCase();
    const statusMode = statusFilterEl ? statusFilterEl.value : "all";

    const filteredRoster = rosterList.filter((st) => {
        const chk = checkedInMap[st.student_id];
        const owners = chk && chk.claimed_box_id ? boxClaims[chk.claimed_box_id] || [] : [];
        const isCollision = Boolean(chk && owners.length > 1);
        const isPresent = Boolean(chk && !isCollision);

        if (statusMode === "present" && !isPresent) return false;
        if (statusMode === "missing" && chk) return false;
        if (statusMode === "collision" && !isCollision) return false;
        if (statusMode === "no_email" && (st.email || "").trim()) return false;

        if (qStr) {
            const hay = `${st.student_id || ""} ${st.name || ""} ${st.email || ""} ${st.group || ""}`.toLowerCase();
            if (!hay.includes(qStr)) return false;
        }
        return true;
    });

    if (countNote) {
        countNote.textContent =
            filteredRoster.length === rosterList.length
                ? `מציג ${rosterList.length} סטודנטים`
                : `מציג ${filteredRoster.length} מתוך ${rosterList.length} סטודנטים`;
    }

    filteredRoster.forEach((st) => {
        const chk = checkedInMap[st.student_id];
        const safeId = String(st.student_id || "").replace(/'/g, "\\'");
        const safeName = String(st.name || "").replace(/'/g, "\\'");
        const safeEmail = String(st.email || "").replace(/'/g, "\\'");
        const safeGroup = String(st.group || "Main").replace(/'/g, "\\'");
        const tr = document.createElement("tr");
        let statusHtml = `<span class="tag tag-amber">טרם דיווח</span>`;
        let boxText = "-";
        let ipText = "-";
        let actionBtns = "";

        if (chk) {
            const owners = chk.claimed_box_id ? boxClaims[chk.claimed_box_id] || [] : [];
            if (owners.length > 1) {
                statusHtml = `<span class="tag tag-red">התנגשות מושב #${chk.claimed_box_id}</span>`;
            } else {
                statusHtml = `<span class="tag tag-green">נוכח מאומת</span>`;
            }
            boxText = chk.claimed_box_id ? `#${chk.claimed_box_id}` : "-";
            ipText = `<code>${chk.client_ip}</code>`;
            actionBtns = `
                <button type="button" class="btn-table" onclick="editRosterStudentEmail('${safeId}', '${safeName}', '${safeEmail}', '${safeGroup}')">עדכון מייל</button>
                <button type="button" class="btn-table danger" onclick="revokeStudentCheckIn('${safeId}', '${safeName}')">ביטול דיווח</button>
                <button type="button" class="btn-table" onclick="removeRosterStudent('${safeId}', '${safeName}')">הסר</button>
            `;
        } else {
            actionBtns = `
                <button type="button" class="btn-table" onclick="editRosterStudentEmail('${safeId}', '${safeName}', '${safeEmail}', '${safeGroup}')">עדכון מייל</button>
                <button type="button" class="btn-table" onclick="manualMarkStudent('${safeId}', '${safeName}')">סימון ידני</button>
                <button type="button" class="btn-table danger" onclick="removeRosterStudent('${safeId}', '${safeName}')">הסר</button>
            `;
        }

        const emailHtml = st.email
            ? `<span>${st.email}</span>`
            : `<span class="tag tag-amber">חסר דוא"ל</span>`;

        tr.innerHTML = `
            <td>${st.student_id}</td>
            <td><strong>${st.name}</strong></td>
            <td class="dir-ltr">${emailHtml}</td>
            <td>${st.group}</td>
            <td>${statusHtml}</td>
            <td>${boxText}</td>
            <td class="dir-ltr">${ipText}</td>
            <td><div class="table-actions">${actionBtns}</div></td>
        `;
        tbody.appendChild(tr);
    });
}

function onRosterFilterChange() {
    if (currentAppState && currentAppState.attendance) {
        renderAttendance(currentAppState.attendance);
    }
}

async function editRosterStudentEmail(studentId, studentName, currentEmail, currentGroup) {
    const nextEmail = prompt(
        `הזן כתובת דוא"ל אקדמית עבור "${studentName}" (${studentId}):`,
        currentEmail || ""
    );
    if (nextEmail === null) return;
    const cleanEmail = nextEmail.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes("@") || !cleanEmail.split("@")[1].includes(".")) {
        showToast('יש להזין כתובת דוא"ל תקינה (לדוגמה: student@ariel.ac.il).', "error");
        return;
    }
    const res = await fetch("/api/roster/add", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
            student_id: studentId,
            name: studentName,
            email: cleanEmail,
            group: currentGroup || "Main",
        }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`כתובת הדוא"ל של ${studentName} עודכנה ל-${cleanEmail}.`);
    } else {
        showToast(data.error || 'שגיאה בעדכון הדוא"ל.', "error");
    }
}

function renderRowFilterAndSeatDropdown(boxes) {
    const rowSel = document.getElementById("mobileRowSelect");
    const sel = document.getElementById("mobileSeatSelect");
    const rowLabels = [];
    boxes.forEach((b) => {
        const rl = b.row_label || "כיתה";
        if (!rowLabels.includes(rl)) rowLabels.push(rl);
    });

    if (rowSel) {
        let rOpts = `<option value="all" ${studentRowFilter === "all" ? "selected" : ""}>כל השורות (${boxes.length})</option>`;
        rowLabels.forEach((rl) => {
            const cnt = boxes.filter((b) => (b.row_label || "כיתה") === rl).length;
            const selectedAttr = studentRowFilter === rl ? "selected" : "";
            rOpts += `<option value="${rl}" ${selectedAttr}>${rl} (${cnt})</option>`;
        });
        rowSel.innerHTML = rOpts;
    }

    if (sel) {
        const filtered = studentRowFilter === "all"
            ? boxes
            : boxes.filter((b) => (b.row_label || "כיתה") === studentRowFilter);
        let opts = `<option value="">בחר מושב מרשימה</option>`;
        filtered.forEach((b) => {
            const selectedAttr = Number(selectedPinId) === Number(b.box_id) ? "selected" : "";
            opts += `<option value="${b.box_id}" ${selectedAttr}>מושב #${b.box_id} (${b.row_label || "כיתה"})</option>`;
        });
        sel.innerHTML = opts;
    }
}

function renderPhotoOverlays(boxes, boxClaims, photoW = 0, photoH = 0) {
    const stuOverlay = document.getElementById("studentPinsOverlay");
    const lecOverlay = document.getElementById("lecturerPinsOverlay");
    if (!pinsVisible || !boxes.length) {
        stuOverlay.innerHTML = "";
        lecOverlay.innerHTML = "";
        return;
    }

    const stuImg = document.getElementById("studentPhotoImg");
    const lecImg = document.getElementById("lecturerPhotoImg");
    const resolveDims = (imgEl) => {
        const srvW = Number(photoW) || 0;
        const srvH = Number(photoH) || 0;
        if (srvW > 0 && srvH > 0) {
            return { natW: srvW, natH: srvH };
        }
        const imgW = imgEl && imgEl.complete && imgEl.naturalWidth > 0 ? imgEl.naturalWidth : 0;
        const imgH = imgEl && imgEl.complete && imgEl.naturalHeight > 0 ? imgEl.naturalHeight : 0;
        return { natW: imgW, natH: imgH };
    };

    const buildOverlayHtml = (interactive, imgEl) => {
        const { natW, natH } = resolveDims(imgEl);
        if (!natW || !natH) return "";
        let html = "";
        const visibleBoxes = interactive && studentRowFilter !== "all"
            ? boxes.filter((b) => (b.row_label || "כיתה") === studentRowFilter || Number(b.box_id) === Number(selectedPinId))
            : boxes;
        visibleBoxes.forEach((b) => {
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

            const clickAttr = interactive ? `onclick="selectPinFromPhoto(event, ${b.box_id})"` : "";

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

    stuOverlay.innerHTML = buildOverlayHtml(true, stuImg);
    lecOverlay.innerHTML = buildOverlayHtml(false, lecImg);
}

function updateSelectedBoxUI(qrMismatch = false) {
    if (!currentAppState || !currentAppState.attendance) return;
    const boxes = currentAppState.attendance.detected_boxes || [];
    const box = selectedPinId !== null
        ? boxes.find((b) => Number(b.box_id) === Number(selectedPinId)) || null
        : null;

    const step2Next = document.getElementById("step2NextBtn");
    const submitBtn = document.getElementById("submitCheckInBtn");
    const cropStrip = document.getElementById("cropPreviewStrip");
    const hasExplicitSelection = Boolean(box);

    if (step2Next) step2Next.disabled = !hasExplicitSelection || qrMismatch;
    if (submitBtn) submitBtn.disabled = !hasExplicitSelection || qrMismatch;
    // Show zoom portrait preview ONLY after a seat is explicitly chosen (keeps mobile photo above fold!)
    if (cropStrip) cropStrip.classList.toggle("hidden", !hasExplicitSelection);

    if (!box) {
        document.getElementById("step2SelectedSeatLabel").textContent = "טרם נבחר מושב — לחץ על דמותך בתמונה";
        document.getElementById("step3SeatLabel").textContent = "טרם נבחר מושב";
        ["selectedPersonZoomCanvas", "step3ZoomCanvas"].forEach((cid) => {
            const c = document.getElementById(cid);
            if (c) c.getContext("2d").clearRect(0, 0, c.width, c.height);
        });
        return;
    }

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
    const allBoxes = currentAppState.attendance.detected_boxes || [];
    const boxes = studentRowFilter === "all"
        ? allBoxes
        : allBoxes.filter((b) => (b.row_label || "כיתה") === studentRowFilter);
    if (!boxes.length) return;

    const img = event.currentTarget;
    const rect = img.getBoundingClientRect();
    const natW = Number(currentAppState.attendance.photo_width) || img.naturalWidth || 0;
    const natH = Number(currentAppState.attendance.photo_height) || img.naturalHeight || 0;
    if (!natW || !natH || !rect.width || !rect.height) return;
    const scaleX = natW / rect.width;
    const scaleY = natH / rect.height;
    const realX = (event.clientX - rect.left) * scaleX;
    const realY = (event.clientY - rect.top) * scaleY;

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
    if (closest) selectPinFromPhoto(event, closest.box_id);
}

async function toggleAttendanceOpenState() {
    const currentlyOpen = Boolean(currentAppState && currentAppState.attendance && currentAppState.attendance.is_open);
    if (
        !currentlyOpen &&
        currentAppState &&
        currentAppState.access_surface === "gateway_cloud" &&
        !localGatewayOnline
    ) {
        showToast("כדי לפתוח רישום נוכחות יש להוריד ולהפעיל תחילה את מפעיל הנוכחות במחשב.", "error");
        toggleGatewaySetupModal(true);
        return;
    }
    const res = await fetch("/api/attendance/toggle", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({}),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(data.is_open ? "רישום הנוכחות נפתח לסטודנטים בכיתה." : "רישום הנוכחות נסגר.");
    }
}

async function submitStudentCheckIn() {
    if (!selectedPinId) {
        showToast("יש לבחור במפורש מושב בתמונת הכיתה לפני השליחה.", "error");
        goToStudentStep(2);
        return;
    }
    const checkbox = document.getElementById("presentCheckbox");
    if (!checkbox.checked) {
        showToast("יש לאשר את הצהרת הנוכחות לפני השליחה.", "error");
        return;
    }

    const res = await fetch("/api/attendance/checkin", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
            student_name: currentUser.full_name,
            student_email: currentUser.email,
            claimed_box_id: selectedPinId,
            session_id: qrSessionId,
            session_token: qrSessionToken,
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
        const hasCol = data.attendance && data.attendance.my_collision;
        showToast(
            hasCol
                ? `הדיווח נקלט אך זוהתה התנגשות על מושב #${selectedPinId} — נדרש אימות מרצה.`
                : `נוכחותך אומתה ונרשמה בהצלחה (מושב #${selectedPinId}).`,
            hasCol ? "error" : "success"
        );
    }
}

async function cancelMyCheckIn() {
    if (!currentUser) return;
    const res = await fetch("/api/attendance/cancel_self", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
            student_name: currentUser.full_name,
            student_email: currentUser.email,
        }),
    });
    const data = await res.json();
    if (data.ok) {
        selectedPinId = null;
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast("דיווח הנוכחות שלך בוטל. ניתן לבחור מיקום חדש בכל עת.");
    } else {
        showToast(data.error || "שגיאה בביטול הדיווח", "error");
    }
}

async function revokeStudentCheckIn(studentId, studentName) {
    const res = await fetch("/api/attendance/revoke", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ student_id: studentId, student_name: studentName || studentId }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`דיווח הנוכחות של ${studentName || studentId} בוטל בהצלחה.`);
    } else {
        showToast(data.error || "שגיאה בביטול הדיווח", "error");
    }
}

async function manualMarkStudent(studentId, studentName) {
    const res = await fetch("/api/attendance/manual_mark", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ student_id: studentId, student_name: studentName || studentId }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`${studentName || studentId} סומן/ה כנוכח/ת באישור מרצה.`);
    } else {
        showToast(data.error || "שגיאה בסימון ידני", "error");
    }
}

async function removeRosterStudent(studentId, studentName) {
    const display = studentName || studentId;
    if (!confirm(`להסיר את "${display}" (${studentId}) מרשימת הסטודנטים של הקורס?`)) return;
    const res = await fetch("/api/roster/remove", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ student_id: studentId, student_name: display }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`${display} הוסר/ה מרשימת הקורס.`);
    } else {
        showToast(data.error || "שגיאה בהסרת סטודנט", "error");
    }
}

async function simulateScenario(scenario) {
    const res = await fetch("/api/attendance/simulate", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ scenario }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        const matched = data.attendance.validation ? data.attendance.validation.reported_count : 0;
        const counted = data.attendance.photo_headcount || matched;
        showToast(
            scenario === "match"
                ? `בוצעה הדמיית התאמה מלאה (${matched}/${counted} סטודנטים).`
                : "בוצעה הדמיית התנגשות על מושב #5.",
            scenario === "match" ? "success" : "error"
        );
    } else {
        showToast(data.error || "לא ניתן להריץ הדמיה", "error");
    }
}

async function startNewSession() {
    const res = await fetch("/api/attendance/start", {
        method: "POST",
        headers: authHeaders(),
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
        headers: authHeaders(),
        body: JSON.stringify({ preset }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`נטענה רשימת סטודנטים (${data.roster_count} רשומים).`);
    }
}

async function uploadCustomRosterCSV(event) {
    const file = event.target.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append("file", file);
    formData.append("course_name", `קורס (${file.name})`);
    const headers = sessionToken ? { Authorization: `Bearer ${sessionToken}` } : {};
    try {
        const res = await fetch("/api/roster/upload", {
            method: "POST",
            headers,
            body: formData,
        });
        const data = await res.json();
        if (data.ok) {
            currentAppState.attendance = data.attendance;
            renderAttendance(data.attendance);
            showToast(`הועלתה רשימה מתוך ${file.name} (${data.roster_count} סטודנטים). סבב הנוכחות אופס לסנכרון.`);
        } else {
            showToast(data.error || "שגיאה בטעינת הקובץ", "error");
        }
    } catch (err) {
        showToast("שגיאת תקשורת בהעלאת קובץ הרשימה", "error");
    }
    event.target.value = "";
}

async function addDynamicStudent(event) {
    if (event) event.preventDefault();
    const nameInput = document.getElementById("newStudentName");
    const emailInput = document.getElementById("newStudentEmail");
    const idInput = document.getElementById("newStudentId");
    const groupInput = document.getElementById("newStudentGroup");

    const name = (nameInput ? nameInput.value : "").trim();
    const email = (emailInput ? emailInput.value : "").trim().toLowerCase();
    const studentId = (idInput ? idInput.value : "").trim();
    const group = (groupInput ? groupInput.value : "").trim() || "Main";

    if (!name) {
        showToast("יש להזין שם מלא של הסטודנט.", "error");
        return;
    }
    if (!email || !email.includes("@") || !email.split("@")[1].includes(".")) {
        showToast('יש להזין כתובת דוא"ל תקינה (לדוגמה: student@ariel.ac.il).', "error");
        return;
    }

    const res = await fetch("/api/roster/add", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
            name,
            email,
            student_id: studentId,
            group,
        }),
    });
    const data = await res.json();
    if (data.ok) {
        if (nameInput) nameInput.value = "";
        if (emailInput) emailInput.value = "";
        if (idInput) idInput.value = "";
        if (groupInput) groupInput.value = "";
        currentAppState.attendance = data.attendance;
        renderAttendance(data.attendance);
        showToast(`הסטודנט/ית "${name}" (${email}) נוסף/ה לרשימה.`);
    } else {
        showToast(data.error || "שגיאה בהוספת סטודנט לרשימה.", "error");
    }
}

async function uploadClassroomPhoto(event) {
    const file = event.target.files[0];
    if (!file) return;

    const expectedSid =
        currentAppState && currentAppState.attendance
            ? currentAppState.attendance.session_id || ""
            : "";

    const sendPhoto = async (resetSession) => {
        const formData = new FormData();
        formData.append("photo", file);
        if (expectedSid) {
            formData.append("expected_session_id", expectedSid);
        }
        if (resetSession) {
            formData.append("reset_session", "true");
        }
        const headers = sessionToken ? { Authorization: `Bearer ${sessionToken}` } : {};
        const res = await fetch("/api/attendance/photo", { method: "POST", headers, body: formData });
        const data = await res.json();
        return { res, data };
    };

    try {
        let { res, data } = await sendPhoto(false);
        if (res.status === 409 && data.requires_reset) {
            const confirmed = confirm(
                `קיימים כבר ${data.existing_checkins} דיווחי נוכחות בסבב הנוכחי (${data.session_id}).\n` +
                "החלפת תמונת הכיתה תפתח סבב חדש, תאפס את הדיווחים ושיוכי המושבים ותנפיק קוד QR חדש.\n\n" +
                "להמשיך ולאפס את הסבב?"
            );
            if (!confirmed) {
                showToast("החלפת התמונה בוטלה — דיווחי הסבב הקיים נשמרו ללא שינוי.");
                event.target.value = "";
                return;
            }
            ({ res, data } = await sendPhoto(true));
        }

        if (data.ok) {
            currentAppState.attendance = data.attendance;
            renderAttendance(data.attendance);
            const resetNote = data.session_reset ? " (נפתח סבב חדש והדיווחים הקודמים אופסו)" : "";
            showToast(
                data.photo_headcount > 0
                    ? `התמונה עובדה (${data.photo_headcount} סטודנטים זוהו) ורישום הנוכחות נפתח${resetNote}.`
                    : `לא זוהו סטודנטים בתמונה (0) — הסשן נותר סגור${resetNote}.`,
                data.photo_headcount > 0 ? "success" : "error"
            );
        } else {
            showToast(data.error || "שגיאה בעיבוד התמונה", "error");
        }
    } catch (err) {
        showToast("שגיאת תקשורת בעת העלאת תמונת הכיתה", "error");
    }
    event.target.value = "";
}

// =====================================================================
// 4. MODULE 2: CLASSROOM DISCUSSION FORUM (FULL CRUD + RBAC)
// =====================================================================

function toggleQuestionComposer(forceState) {
    const card = document.getElementById("qaComposerCard");
    if (!card) return;
    const shouldOpen = typeof forceState === "boolean" ? forceState : card.classList.contains("hidden");
    card.classList.toggle("hidden", !shouldOpen);
    if (shouldOpen) document.getElementById("commentText").focus();
}

function selectComposerCategory(btnEl) {
    selectedComposerCategory = btnEl.getAttribute("data-cat") || "שאלה על החומר";
    document.querySelectorAll(".cat-chip").forEach((c) => c.classList.toggle("active", c === btnEl));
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
    editingCommentId = null;
    openReplyCommentId = openReplyCommentId === commentId ? null : commentId;
    if (currentAppState) renderComments(currentAppState.comments);
    if (openReplyCommentId) {
        const inp = document.getElementById(`replyInput_${commentId}`);
        if (inp) inp.focus();
    }
}

function toggleEditComment(commentId) {
    openReplyCommentId = null;
    editingCommentId = editingCommentId === commentId ? null : commentId;
    if (currentAppState) renderComments(currentAppState.comments);
    if (editingCommentId) {
        const inp = document.getElementById(`editCommentInput_${commentId}`);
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
    return parts.length >= 2 ? parts[0][0] + parts[1][0] : parts[0].slice(0, 2);
}

function renderComments(comments) {
    const container = document.getElementById("commentsListContainer");
    const list = comments || [];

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
            const showEditInput = c.can_edit && editingCommentId === c.comment_id;

            const primaryActionHtml = isLecturer
                ? `<button type="button" class="action-link" onclick="toggleReplyBox('${c.comment_id}')">${c.lecturer_reply ? "עריכת תשובת מרצה" : "הוספת תשובת מרצה"}</button>`
                : "";
            const menuItems = [];
            if (isLecturer) {
                if (c.lecturer_reply) {
                    menuItems.push(`<button type="button" class="action-link danger" onclick="clearLecturerReply('${c.comment_id}')">מחיקת תשובה</button>`);
                }
                menuItems.push(`<button type="button" class="action-link" onclick="pinComment('${c.comment_id}')">${c.pinned ? "ביטול הצמדה" : "הצמד לראש הדיון"}</button>`);
                menuItems.push(`<button type="button" class="action-link" onclick="resolveComment('${c.comment_id}')">${c.resolved ? "סמן כפתוחה" : "סמן כנענתה"}</button>`);
            }
            if (c.can_edit) {
                menuItems.push(`<button type="button" class="action-link" onclick="toggleEditComment('${c.comment_id}')">עריכת שאלה</button>`);
            }
            if (c.can_delete) {
                menuItems.push(`<button type="button" class="action-link danger" onclick="deleteComment('${c.comment_id}')">מחיקה</button>`);
            }
            const overflowMenuHtml = menuItems.length
                ? `<details class="card-actions-menu"><summary aria-label="פעולות נוספות">פעולות ⋯</summary><div class="card-actions-popover">${menuItems.join("")}</div></details>`
                : "";
            const hasActions = Boolean(primaryActionHtml || overflowMenuHtml);

            return `
            <article class="discussion-card ${c.pinned ? "is-pinned" : ""} ${c.resolved ? "is-resolved" : ""}">
                <button type="button" class="vote-rail ${votedClass}" onclick="toggleCommentLike('${c.comment_id}')" title="${c.liked_by_me ? "לחץ לביטול הדירוג" : "דרג שאלה זו"}">
                    <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polyline points="18 15 12 9 6 15"/></svg>
                    <span class="vote-count">${c.upvotes}</span>
                    <span class="vote-caption">${c.liked_by_me ? "מדורג" : "דירוג"}</span>
                </button>

                <div class="discussion-main">
                    <div class="discussion-meta">
                        <div class="author-cluster">
                            <span class="author-avatar ${c.is_anonymous ? "anon" : ""}">${avatarInner}</span>
                            <span class="author-name">${c.author}</span>
                            <span class="dot-sep"></span>
                            <span class="post-time">${c.created_at}${c.edited ? " · נערך" : ""}</span>
                        </div>
                        <div class="badge-cluster">
                            ${c.pinned ? `<span class="pin-tag">מוצמד</span>` : ""}
                            <span class="cat-badge ${catClass}">${c.category || "שאלה על החומר"}</span>
                            ${c.resolved ? `<span class="tag tag-green">נענה</span>` : ""}
                        </div>
                    </div>

                    ${
                        showEditInput
                            ? `<div class="edit-box-inline">
                                <textarea id="editCommentInput_${c.comment_id}" rows="2" class="input">${c.text}</textarea>
                                <div class="btn-group" style="margin-top:8px;justify-content:flex-end;">
                                    <button type="button" class="btn btn-ghost btn-sm" onclick="toggleEditComment('${c.comment_id}')">ביטול</button>
                                    <button type="button" class="btn btn-primary btn-sm" onclick="saveEditedComment('${c.comment_id}')">שמירת עריכה</button>
                                </div>
                               </div>`
                            : `<div class="discussion-text">${c.text}</div>`
                    }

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

                    ${hasActions ? `<div class="discussion-actions">${primaryActionHtml}${overflowMenuHtml}</div>` : ""}

                    ${
                        showReplyInput
                            ? `<div class="reply-drawer">
                                <input id="replyInput_${c.comment_id}" type="text" value="${(c.lecturer_reply || "").replace(/"/g, "&quot;")}" placeholder="הקלד תשובה רשמית לכיתה..." class="input input-sm" style="flex:1;" onkeydown="if(event.key==='Enter') submitLecturerReply('${c.comment_id}')" />
                                <button type="button" class="btn btn-primary btn-sm" onclick="submitLecturerReply('${c.comment_id}')">שמירה</button>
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
        headers: authHeaders(),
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

async function saveEditedComment(commentId) {
    const input = document.getElementById(`editCommentInput_${commentId}`);
    if (!input || !input.value.trim()) return;
    const res = await fetch("/api/comments/edit", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ comment_id: commentId, text: input.value.trim() }),
    });
    const data = await res.json();
    if (data.ok) {
        editingCommentId = null;
        currentAppState.comments = data.comments;
        renderComments(data.comments);
        showToast("השאלה עודכנה בהצלחה.");
    } else {
        showToast(data.error || "שגיאה בעריכת השאלה", "error");
    }
}

async function deleteComment(commentId) {
    if (!confirm("האם למחוק שאלה זו לצמיתות?")) return;
    const res = await fetch("/api/comments/delete", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ comment_id: commentId }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.comments = data.comments;
        renderComments(data.comments);
        showToast("השאלה נמחקה.");
    } else {
        showToast(data.error || "אין הרשאה למחוק שאלה זו", "error");
    }
}

async function toggleCommentLike(commentId) {
    if (!currentUser) return;
    const res = await fetch("/api/comments/upvote", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ comment_id: commentId, voter_key: currentUser.email, strict: false }),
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
        headers: authHeaders(),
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
        headers: authHeaders(),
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
        headers: authHeaders(),
        body: JSON.stringify({ comment_id: commentId, lecturer_reply: input.value.trim() }),
    });
    const data = await res.json();
    if (data.ok) {
        openReplyCommentId = null;
        currentAppState.comments = data.comments;
        renderComments(data.comments);
        showToast("תשובת המרצה נשמרה.");
    }
}

async function clearLecturerReply(commentId) {
    const res = await fetch("/api/comments/resolve", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ comment_id: commentId, clear_reply: true }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.comments = data.comments;
        renderComments(data.comments);
        showToast("תשובת המרצה הוסרה.");
    }
}

// =====================================================================
// 5. MODULE 3: LIVE POLLS (FULL LIFECYCLE: LOCK/REOPEN/RESET/DELETE/UNVOTE)
// =====================================================================

function togglePollBuilder(forceState) {
    const card = document.getElementById("pollBuilderCard");
    if (!card) return;
    const shouldOpen = typeof forceState === "boolean" ? forceState : card.classList.contains("hidden");
    card.classList.toggle("hidden", !shouldOpen);
    if (shouldOpen) document.getElementById("customPollQuestion").focus();
}

function addPollOptionField() {
    const list = document.getElementById("pollOptionsBuilderList");
    if (!list) return;
    const idx = list.querySelectorAll(".poll-opt-input").length + 1;
    const row = document.createElement("div");
    row.className = "poll-opt-row";
    row.innerHTML = `
        <input type="text" class="input input-sm poll-opt-input" placeholder="אפשרות ${idx}" />
        <button type="button" class="icon-close" onclick="removePollOptionField(this)" title="הסר אפשרות">
            <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
        </button>
    `;
    list.appendChild(row);
    row.querySelector("input").focus();
}

function removePollOptionField(btn) {
    const list = document.getElementById("pollOptionsBuilderList");
    if (!list || list.querySelectorAll(".poll-opt-row").length <= 2) {
        showToast("סקר חייב להכיל לפחות 2 אפשרויות תשובה.", "error");
        return;
    }
    btn.closest(".poll-opt-row").remove();
}

function renderPolls(poll, allPolls = []) {
    const container = document.getElementById("activePollContainer");
    const cancelBtn = document.getElementById("cancelPollVoteBtn");
    const statVotes = document.getElementById("pollStatTotalVotes");
    const statTime = document.getElementById("pollStatCreatedAt");
    const isLecturer = currentUser && currentUser.role === "lecturer";

    if (!poll) {
        container.innerHTML = `<div class="empty-forum-state">אין סקר פעיל כרגע בשיעור.</div>`;
        cancelBtn.classList.add("hidden");
        if (statVotes) statVotes.textContent = "0";
        const historySec = document.getElementById("pollHistorySection");
        if (historySec) historySec.classList.add("hidden");
        return;
    }

    if (statVotes) statVotes.textContent = poll.total_votes;
    if (statTime) {
        statTime.textContent = poll.is_active
            ? `פתוח להצבעה (${poll.created_at})`
            : `ההצבעה סגורה — תוצאות סופיות`;
    }
    cancelBtn.classList.toggle("hidden", !(poll.has_voted && poll.is_active));

    const maxVotes = Math.max(0, ...poll.options.map((o) => poll.votes[o] || 0));

    const optionsHtml = poll.options
        .map((opt) => {
            const count = poll.votes[opt] || 0;
            const pct = poll.percentages[opt] || 0;
            const isMine = poll.my_choice === opt;
            const isLeading = maxVotes > 0 && count === maxVotes;
            const safeOpt = opt.replace(/'/g, "\\'");
            const clickAttr = poll.is_active
                ? `onclick="voteInPoll('${poll.poll_id}', '${safeOpt}')"`
                : "disabled";

            return `
            <button type="button" class="poll-choice-card ${isMine ? "is-chosen" : ""} ${isLeading ? "is-leading" : ""} ${!poll.is_active ? "is-locked" : ""}" aria-pressed="${isMine}" ${clickAttr}>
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
            </button>
        `;
        })
        .join("");

    const lecturerPollControls = isLecturer
        ? `
        <div class="btn-group">
            <button type="button" class="btn btn-secondary btn-sm" onclick="togglePollLock('${poll.poll_id}')">
                ${poll.is_active ? "סגירת הצבעה" : "פתיחה מחדש"}
            </button>
            <button type="button" class="btn btn-secondary btn-sm" onclick="resetPollVotes('${poll.poll_id}')">
                איפוס הצבעות
            </button>
            <button type="button" class="btn btn-ghost btn-sm" style="color:var(--red-ink);" onclick="deletePoll('${poll.poll_id}')">
                מחיקת סקר
            </button>
        </div>`
        : `<span>הצבעה אחת לכל סטודנט מאומת</span>`;

    container.innerHTML = `
        <div class="row-between" style="margin-bottom:6px;">
            <div class="live-poll-question" style="margin-bottom:0;">${poll.question}</div>
            <span class="tag ${poll.is_active ? "tag-green" : "tag-amber"}">
                ${poll.is_active ? "פתוח להצבעה" : "הצבעה נעולה"}
            </span>
        </div>
        <div class="live-poll-hint">
            ${
                !poll.is_active
                    ? "המרצה נעל את ההצבעה בסקר זה. מוצגות התוצאות הסופיות."
                    : poll.has_voted
                    ? "הצבעתך נקלטה. ניתן ללחוץ על אפשרות אחרת לשינוי בחירה, או שוב על בחירתך לביטול."
                    : "לחץ על אחת האפשרויות כדי להצביע. התוצאות מתעדכנות בזמן אמת."
            }
        </div>
        <div class="poll-options-stack">${optionsHtml}</div>
        <div class="poll-card-footer">
            <span>מזהה סקר: <code>${poll.poll_id}</code></span>
            ${lecturerPollControls}
        </div>
    `;

    // Render Past Polls History with Lecturer Reactivate & Delete Controls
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
                    const pastActions = isLecturer
                        ? `
                        <div class="table-actions">
                            <button type="button" class="btn-table" onclick="togglePollLock('${p.poll_id}', true)">הפעל מחדש</button>
                            <button type="button" class="btn-table danger" onclick="deletePoll('${p.poll_id}')">מחק</button>
                        </div>`
                        : "";
                    return `
                    <div class="poll-history-item">
                        <div>
                            <strong>${p.question}</strong>
                            <div class="card-sub">תוצאה מובילה: ${topOpt} (${p.percentages[topOpt] || 0}%) · ${p.total_votes} מצביעים</div>
                        </div>
                        ${pastActions}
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
        headers: authHeaders(),
        body: JSON.stringify({ poll_id: pollId, option, voter_key: currentUser.email }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.active_poll = data.active_poll;
        currentAppState.polls = data.polls || currentAppState.polls;
        renderPolls(data.active_poll, currentAppState.polls);
        showToast(!data.active_poll.has_voted ? "הצבעתך בסקר בוטלה." : `בחירתך ("${data.active_poll.my_choice}") נשמרה.`);
    } else {
        showToast(data.error || "לא ניתן להצביע בסקר זה", "error");
    }
}

async function cancelMyPollVote() {
    if (!currentUser || !currentAppState || !currentAppState.active_poll) return;
    const res = await fetch("/api/polls/vote", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
            poll_id: currentAppState.active_poll.poll_id,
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

async function togglePollLock(pollId, activate = null) {
    const body = { poll_id: pollId };
    if (activate !== null) body.activate = activate;
    const res = await fetch("/api/polls/toggle_status", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify(body),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.active_poll = data.active_poll;
        currentAppState.polls = data.polls || [];
        renderPolls(data.active_poll, currentAppState.polls);
        showToast("סטטוס הסקר עודכן.");
    } else {
        showToast(data.error || "שגיאה בעדכון הסקר", "error");
    }
}

async function resetPollVotes(pollId) {
    if (!confirm("לאפס את כל ההצבעות בסקר זה ל-0?")) return;
    const res = await fetch("/api/polls/reset", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ poll_id: pollId }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.active_poll = data.active_poll;
        currentAppState.polls = data.polls || [];
        renderPolls(data.active_poll, currentAppState.polls);
        showToast("כל ההצבעות בסקר אופסו.");
    }
}

async function deletePoll(pollId) {
    if (!confirm("למחוק סקר זה לצמיתות?")) return;
    const res = await fetch("/api/polls/delete", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ poll_id: pollId }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.active_poll = data.active_poll;
        currentAppState.polls = data.polls || [];
        renderPolls(data.active_poll, currentAppState.polls);
        showToast("הסקר נמחק.");
    }
}

async function launchPresetPoll(presetKey) {
    const res = await fetch("/api/polls", {
        method: "POST",
        headers: authHeaders(),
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
        headers: authHeaders(),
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
// 6. MODULE 4: LECTURE SUMMARIES (GENERATE, UPLOAD, EDIT, DELETE, EXPORT)
// =====================================================================

function toggleSummaryGenerator(forceState) {
    const card = document.getElementById("summaryGeneratorCard");
    if (!card) return;
    const shouldOpen = typeof forceState === "boolean" ? forceState : card.classList.contains("hidden");
    card.classList.toggle("hidden", !shouldOpen);
}

function setSummarySearch(q) {
    summarySearchQuery = (q || "").trim().toLowerCase();
    if (currentAppState) renderSummaries(currentAppState.summaries);
}

function loadTranscriptFile(event) {
    const file = event.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (e) => {
        document.getElementById("videoTranscriptInput").value = e.target.result;
        document.getElementById("videoTitleInput").value = file.name.replace(/\.[^.]+$/, "");
        showToast(`קובץ התמלול "${file.name}" נטען ומוכן להפקת סיכום.`);
    };
    reader.readAsText(file, "UTF-8");
}

async function uploadMediaRecording(event) {
    const file = event.target.files[0];
    if (!file) return;
    const title =
        document.getElementById("videoTitleInput").value.trim() ||
        file.name.replace(/\.[^.]+$/, "");
    const formData = new FormData();
    formData.append("media", file);
    formData.append("title", title);
    const headers = sessionToken ? { Authorization: `Bearer ${sessionToken}` } : {};
    showToast(`מעבד הקלטת מדיה (${file.name})...`);
    try {
        const res = await fetch("/api/video/summarize", {
            method: "POST",
            headers,
            body: formData,
        });
        const data = await res.json();
        if (data.ok) {
            toggleSummaryGenerator(false);
            currentAppState.summaries = data.summaries;
            renderSummaries(data.summaries);
            showToast(`הקלטת "${file.name}" תומללה וסוכמה בהצלחה.`);
        } else {
            showToast(data.error || "שגיאה בעיבוד קובץ המדיה", "error");
        }
    } catch (err) {
        showToast("שגיאת תקשורת בעת העלאת קובץ המדיה", "error");
    }
    event.target.value = "";
}

function toggleEditSummary(summaryId) {
    editingSummaryId = editingSummaryId === summaryId ? null : summaryId;
    if (currentAppState) renderSummaries(currentAppState.summaries);
}

function toggleExpandSummary(summaryId) {
    if (expandedSummaryIds.has(summaryId)) {
        expandedSummaryIds.delete(summaryId);
    } else {
        expandedSummaryIds.add(summaryId);
    }
    if (currentAppState) renderSummaries(currentAppState.summaries);
}

function exportSummaryMarkdown(summaryId) {
    if (!currentAppState) return;
    const s = (currentAppState.summaries || []).find((x) => x.summary_id === summaryId);
    if (!s) return;
    const md = [
        `# ${s.title}`,
        `תאריך: ${s.created_at} | מנוע: ${s.engine_used}`,
        "",
        "## תקציר מנהלים",
        s.overview,
        "",
        "## מושגי מפתח",
        ...s.key_concepts.map((c) => `- ${c}`),
        "",
        "## שאלות שעלו בשיעור",
        ...s.questions_raised.map((q) => `- ${q}`),
        "",
        "## משימות להמשך",
        ...s.action_items.map((a) => `- [ ] ${a}`),
    ].join("\n");

    const blob = new Blob(["\ufeff" + md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${s.summary_id}_summary.md`;
    a.click();
    URL.revokeObjectURL(url);
}

function renderSummaries(summaries) {
    const container = document.getElementById("summariesContainer");
    const list = summaries || [];
    const statEl = document.getElementById("summaryCountStat");
    if (statEl) statEl.textContent = list.length;

    const isLecturer = currentUser && currentUser.role === "lecturer";
    const filtered = list.filter((s) => {
        if (!summarySearchQuery) return true;
        const hay = `${s.title} ${s.overview} ${s.key_concepts.join(" ")} ${s.action_items.join(" ")}`.toLowerCase();
        return hay.includes(summarySearchQuery);
    });

    if (!filtered.length) {
        container.innerHTML = `<div class="empty-forum-state">לא נמצאו סיכומי הרצאות להצגה.</div>`;
        return;
    }

    container.innerHTML = filtered
        .map((s) => {
            const isEditing = isLecturer && editingSummaryId === s.summary_id;
            const isExpanded = expandedSummaryIds.has(s.summary_id);
            const shortOverview =
                !isExpanded && s.overview && s.overview.length > 210
                    ? `${s.overview.slice(0, 207).trim()}...`
                    : s.overview;
            const lecturerBtns = isLecturer
                ? `
                <button type="button" class="btn btn-secondary btn-sm" onclick="toggleEditSummary('${s.summary_id}')">עריכה</button>
                <button type="button" class="btn btn-ghost btn-sm" style="color:var(--red-ink);" onclick="deleteSummary('${s.summary_id}')">מחיקה</button>
                `
                : "";

            return `
            <article class="summary-exec-card">
                <div class="summary-exec-head">
                    <div>
                        <div class="summary-exec-title">${s.title}</div>
                        <div class="card-sub">${s.created_at} · ${s.engine_used}</div>
                    </div>
                    <div class="btn-group">
                        <button type="button" class="btn btn-secondary btn-sm" onclick="exportSummaryMarkdown('${s.summary_id}')">הורדה (.md)</button>
                        ${lecturerBtns}
                    </div>
                </div>

                ${
                    isEditing
                        ? `<div class="edit-box-inline" style="margin-top:0;margin-bottom:12px;">
                            <div class="field">
                                <label>כותרת הסיכום</label>
                                <input id="editSumTitle_${s.summary_id}" type="text" value="${s.title.replace(/"/g, "&quot;")}" class="input input-sm" />
                            </div>
                            <div class="field">
                                <label>תקציר מנהלים</label>
                                <textarea id="editSumOverview_${s.summary_id}" rows="3" class="input">${s.overview}</textarea>
                            </div>
                            <div class="btn-group" style="justify-content:flex-end;">
                                <button type="button" class="btn btn-ghost btn-sm" onclick="toggleEditSummary('${s.summary_id}')">ביטול</button>
                                <button type="button" class="btn btn-primary btn-sm" onclick="saveEditedSummary('${s.summary_id}')">שמירת שינויים</button>
                            </div>
                           </div>`
                        : `<div class="summary-overview">${shortOverview}</div>`
                }

                <button type="button" class="btn btn-secondary btn-sm summary-expand-btn" onclick="toggleExpandSummary('${s.summary_id}')">
                    ${isExpanded ? "הסתרת הסיכום המלא" : "קריאת הסיכום המלא"}
                </button>

                ${
                    isExpanded
                        ? `<div class="summary-grid-3 mt-12">
                            <div class="summary-col">
                                <div class="summary-col-title">מושגי מפתח</div>
                                <ul>${s.key_concepts.map((c) => `<li>${c}</li>`).join("")}</ul>
                            </div>
                            <div class="summary-col">
                                <div class="summary-col-title">שאלות שעלו בכיתה</div>
                                <ul>${s.questions_raised.map((q) => `<li>${q}</li>`).join("")}</ul>
                            </div>
                            <div class="summary-col">
                                <div class="summary-col-title">משימות להמשך</div>
                                <ul>${s.action_items.map((a) => `<li>${a}</li>`).join("")}</ul>
                            </div>
                           </div>`
                        : ""
                }
            </article>
        `;
        })
        .join("");
}

async function saveEditedSummary(summaryId) {
    const title = document.getElementById(`editSumTitle_${summaryId}`).value.trim();
    const overview = document.getElementById(`editSumOverview_${summaryId}`).value.trim();
    const res = await fetch("/api/video/edit", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ summary_id: summaryId, title, overview }),
    });
    const data = await res.json();
    if (data.ok) {
        editingSummaryId = null;
        currentAppState.summaries = data.summaries;
        renderSummaries(data.summaries);
        showToast("סיכום ההרצאה עודכן.");
    } else {
        showToast(data.error || "שגיאה בעדכון הסיכום", "error");
    }
}

async function deleteSummary(summaryId) {
    if (!confirm("למחוק סיכום הרצאה זה?")) return;
    const res = await fetch("/api/video/delete", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ summary_id: summaryId }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.summaries = data.summaries;
        renderSummaries(data.summaries);
        showToast("הסיכום נמחק.");
    } else {
        showToast(data.error || "שגיאה במחיקת הסיכום", "error");
    }
}

async function loadSampleTranscript() {
    const res = await fetch("/api/video/summarize", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
            title: "הרצאה מוקלטת — תכנון ארכיטקטורה ו-KISS",
            use_sample_transcript: true,
        }),
    });
    const data = await res.json();
    if (data.ok) {
        toggleSummaryGenerator(false);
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
        headers: authHeaders(),
        body: JSON.stringify({ title, transcript_text: transcript }),
    });
    const data = await res.json();
    if (data.ok) {
        document.getElementById("videoTranscriptInput").value = "";
        toggleSummaryGenerator(false);
        currentAppState.summaries = data.summaries;
        renderSummaries(data.summaries);
        showToast("סיכום ההרצאה הופק בהצלחה.");
    }
}

// =====================================================================
// 7. MODULE 5: HOMEWORK COHORT REVIEW (BATCH CSV, DETAIL MODAL, DELETE, EXPORT)
// =====================================================================

function toggleHomeworkSubmitDrawer(forceState) {
    const card = document.getElementById("hwSubmitCard");
    if (!card) return;
    const shouldOpen = typeof forceState === "boolean" ? forceState : card.classList.contains("hidden");
    card.classList.toggle("hidden", !shouldOpen);
    if (shouldOpen) document.getElementById("hwRepoUrl").focus();
}

function setHomeworkSearch(q) {
    homeworkSearchQuery = (q || "").trim().toLowerCase();
    if (currentAppState) renderHomework(currentAppState.homework_comparison);
}

function downloadHomeworkCSV() {
    window.location.href = "/api/homework/export";
}

function renderScoreCell(val) {
    return `
        <span class="score-cell">
            <span>${val}</span>
            <span class="score-bar-mini"><span class="score-bar-mini-fill" style="width:${val}%;"></span></span>
        </span>
    `;
}

function formatShortRepoName(repoUrl) {
    try {
        const u = new URL(repoUrl);
        const parts = u.pathname.split("/").filter(Boolean);
        if (parts.length >= 2) {
            return `${parts[0]}/${parts[1].replace(/\.git$/i, "")}`;
        }
    } catch (e) {}
    return repoUrl;
}

function renderHomework(comp) {
    if (!comp) return;
    const avgs = comp.class_averages || { overall: 0, oop: 0, docs: 0, tests: 0 };
    document.getElementById("hwStatCount").textContent = comp.count || 0;
    document.getElementById("hwStatAvg").textContent = avgs.overall;
    document.getElementById("hwAvgOverall").textContent = avgs.overall;
    document.getElementById("hwAvgOop").textContent = avgs.oop;
    document.getElementById("hwAvgDocs").textContent = avgs.docs;
    document.getElementById("hwAvgTests").textContent = avgs.tests;
    document.getElementById("homeworkInsightBanner").textContent = comp.comparison_insights;

    const list = (comp.ranked_reviews || []).filter((r) => {
        if (!homeworkSearchQuery) return true;
        return `${r.student_name} ${r.repo_url}`.toLowerCase().includes(homeworkSearchQuery);
    });

    const tbody = document.getElementById("homeworkTableBody");
    const mobileList = document.getElementById("homeworkMobileCards");
    tbody.innerHTML = "";
    if (mobileList) mobileList.innerHTML = "";

    if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:20px;">אין מאגרים תואמים לסינון.</td></tr>`;
        if (mobileList) {
            mobileList.innerHTML = `<div class="empty-forum-state">אין מאגרים תואמים לסינון.</div>`;
        }
        return;
    }

    list.forEach((r, idx) => {
        const safeUrl = r.repo_url.replace(/'/g, "\\'");
        const safeName = r.student_name.replace(/'/g, "\\'");
        const shortRepo = formatShortRepoName(r.repo_url);
        const tr = document.createElement("tr");
        const deleteBtn = r.can_delete
            ? `<button type="button" class="btn-table danger" onclick="deleteHomeworkReview('${safeUrl}')">מחיקה</button>`
            : "";

        tr.innerHTML = `
            <td><strong>#${idx + 1}</strong></td>
            <td><strong>${r.student_name}</strong></td>
            <td class="dir-ltr"><a href="${r.repo_url}" target="_blank" rel="noopener" title="${r.repo_url}">${shortRepo}</a></td>
            <td>${renderScoreCell(r.oop_score)}</td>
            <td>${renderScoreCell(r.docs_score)}</td>
            <td>${renderScoreCell(r.tests_score)}</td>
            <td><span class="tag ${r.overall_score >= 85 ? "tag-green" : "tag-amber"}">${r.overall_score}/100</span></td>
            <td>
                <div class="table-actions">
                    <button type="button" class="btn-table" onclick="openHomeworkDetailModal('${safeUrl}')">דו"ח מלא</button>
                    <button type="button" class="btn-table" onclick="reanalyzeRepo('${safeUrl}', '${safeName}')">ניתוח מחדש</button>
                    ${deleteBtn}
                </div>
            </td>
        `;
        tbody.appendChild(tr);

        if (mobileList) {
            const card = document.createElement("article");
            card.className = "hw-mobile-card";
            card.innerHTML = `
                <div class="hw-mobile-top">
                    <div>
                        <a href="${r.repo_url}" target="_blank" rel="noopener" class="hw-mobile-repo dir-ltr">${shortRepo}</a>
                        <div class="hw-mobile-student">#${idx + 1} · ${r.student_name}</div>
                    </div>
                    <span class="tag ${r.overall_score >= 85 ? "tag-green" : "tag-amber"}">${r.overall_score}/100</span>
                </div>
                <div class="hw-mobile-foot">
                    <button type="button" class="btn btn-primary btn-sm btn-touch" onclick="openHomeworkDetailModal('${safeUrl}')">דו"ח מלא</button>
                    <div class="btn-group">
                        <button type="button" class="btn btn-secondary btn-sm" onclick="reanalyzeRepo('${safeUrl}', '${safeName}')">רענן</button>
                        ${r.can_delete ? `<button type="button" class="btn btn-ghost btn-sm" style="color:var(--red-ink);" onclick="deleteHomeworkReview('${safeUrl}')">מחיקה</button>` : ""}
                    </div>
                </div>
            `;
            mobileList.appendChild(card);
        }
    });
}

function openHomeworkDetailModal(repoUrl) {
    if (!currentAppState || !currentAppState.homework_comparison) return;
    const item = (currentAppState.homework_comparison.ranked_reviews || []).find(
        (r) => r.repo_url === repoUrl
    );
    if (!item) return;

    document.getElementById("hwDetailTitle").textContent = `דו"ח סקירת עומק — ${item.student_name}`;
    const filesList = (item.files_inspected || []).length
        ? `<div class="summary-col" style="margin-bottom:10px;">
                <div class="summary-col-title">קבצים שנקראו בפועל מהמאגר (${item.files_inspected.length})</div>
                <div class="dir-ltr" style="font-size:12px; color:var(--muted); line-height:1.6;">
                    ${item.files_inspected.map((f) => `<code>${f}</code>`).join(" · ")}
                </div>
           </div>`
        : "";
    const engineMeta = item.analysis_engine
        ? `<div class="card-sub" style="margin-bottom:10px;">מנוע ניתוח: <strong>${item.analysis_engine}</strong> · ${item.architecture_notes || ""}</div>`
        : "";
    document.getElementById("hwDetailBody").innerHTML = `
        <div class="hw-detail-scores">
            <div class="hw-detail-box"><span>ציון משוקלל</span><strong>${item.overall_score}</strong></div>
            <div class="hw-detail-box"><span>איכות קוד</span><strong>${item.oop_score}</strong></div>
            <div class="hw-detail-box"><span>תיעוד ומלל</span><strong>${item.docs_score}</strong></div>
            <div class="hw-detail-box"><span>בדיקות</span><strong>${item.tests_score}</strong></div>
        </div>
        ${engineMeta}
        <div class="callout-strip" style="margin-bottom:12px;">${item.summary}</div>
        ${filesList}
        <div class="summary-col" style="margin-bottom:10px;">
            <div class="summary-col-title">נקודות חוזקה שאותרו</div>
            <ul>${item.strengths.map((s) => `<li>${s}</li>`).join("")}</ul>
        </div>
        <div class="summary-col">
            <div class="summary-col-title">המלצות לשיפור</div>
            <ul>${item.improvements.map((i) => `<li>${i}</li>`).join("")}</ul>
        </div>
    `;
    document.getElementById("hwDetailModal").classList.remove("hidden");
}

function closeHomeworkDetailModal() {
    document.getElementById("hwDetailModal").classList.add("hidden");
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
    showToast("שולף קבצים מ-GitHub ומריץ ניתוח עומק ברקע...");
    try {
        const res = await fetch("/api/homework/review", {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ student_name: studentName, repo_url: repoUrl }),
        });
        const data = await res.json();
        if (data.ok) {
            document.getElementById("hwRepoUrl").value = "";
            toggleHomeworkSubmitDrawer(false);
            currentAppState.homework_comparison = data.homework_comparison;
            renderHomework(data.homework_comparison);
            showToast(`מאגר המטלה של ${studentName} נותח ונשמר.`);
            if (data.review && data.review.repo_url) {
                openHomeworkDetailModal(data.review.repo_url);
            }
        } else {
            showToast(data.error || "שגיאה בניתוח המאגר", "error");
        }
    } catch (err) {
        showToast("שגיאת תקשורת מול השרת בעת ניתוח המאגר.", "error");
    }
}

async function reanalyzeRepo(repoUrl, studentName) {
    showToast(`שולף קבצים מ-GitHub ומריץ ניתוח מחדש עבור ${studentName}...`);
    try {
        const res = await fetch("/api/homework/review", {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ student_name: studentName, repo_url: repoUrl }),
        });
        const data = await res.json();
        if (data.ok) {
            currentAppState.homework_comparison = data.homework_comparison;
            renderHomework(data.homework_comparison);
            showToast(`המאגר של ${studentName} נותח מחדש בהצלחה.`);
            if (data.review && data.review.repo_url) {
                openHomeworkDetailModal(data.review.repo_url);
            }
        } else {
            showToast(data.error || "שגיאה בניתוח מחדש של המאגר", "error");
        }
    } catch (err) {
        showToast("שגיאת תקשורת מול השרת בעת ניתוח מחדש.", "error");
    }
}

async function deleteHomeworkReview(repoUrl) {
    if (!confirm("להסיר מאגר זה מטבלת ההשוואה?")) return;
    const res = await fetch("/api/homework/delete", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ repo_url: repoUrl }),
    });
    const data = await res.json();
    if (data.ok) {
        currentAppState.homework_comparison = data.homework_comparison;
        renderHomework(data.homework_comparison);
        showToast("המאגר הוסר מטבלת ההשוואה.");
    } else {
        showToast(data.error || "אין הרשאה להסיר מאגר זה", "error");
    }
}

function uploadHomeworkBatchCSV(event) {
    const file = event.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async (e) => {
        const res = await fetch("/api/homework/batch", {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ csv_text: e.target.result }),
        });
        const data = await res.json();
        if (data.ok) {
            currentAppState.homework_comparison = data.homework_comparison;
            renderHomework(data.homework_comparison);
            showToast(`נותחו בהצלחה ${data.added_count} מאגרים מתוך ${file.name}.`);
        } else {
            showToast(data.error || "שגיאה בטעינת קובץ המאגרים", "error");
        }
    };
    reader.readAsText(file, "UTF-8");
}

async function loadSampleHomeworkBatch() {
    const res = await fetch("/api/homework/batch", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ use_sample_csv: true }),
    });
    const data = await res.json();
    if (data.ok) {
        toggleHomeworkSubmitDrawer(false);
        currentAppState.homework_comparison = data.homework_comparison;
        renderHomework(data.homework_comparison);
        showToast(`נטענו ונותחו ${data.added_count} מאגרי דוגמה כיתתיים.`);
    }
}
