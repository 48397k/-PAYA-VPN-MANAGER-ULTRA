const BASE = document.body.dataset.base;
let csrfToken = "";
let currentUsers = [];

const $ = id => document.getElementById(id);

async function api(endpoint, options = {}) {
    const headers = {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
        ...(options.headers || {})
    };

    const response = await fetch(BASE + endpoint, {
        ...options,
        headers,
        credentials: "same-origin"
    });

    const data = await response.json();

    if (response.status === 401) {
        showLogin();
        throw new Error("لطفاً دوباره وارد شوید.");
    }

    if (!response.ok) {
        throw new Error(data.error || "خطا در اجرای درخواست");
    }

    return data;
}

function notify(message) {
    const toast = $("toast");
    toast.textContent = message;
    toast.classList.add("show");
    setTimeout(() => toast.classList.remove("show"), 3000);
}

function showLogin() {
    $("dashboard").classList.add("hidden");
    $("loginScreen").classList.remove("hidden");
}

function showDashboard() {
    $("loginScreen").classList.add("hidden");
    $("dashboard").classList.remove("hidden");
}

async function checkSession() {
    try {
        const data = await api("/api/session");
        csrfToken = data.csrf_token;
        showDashboard();
        await refreshAll();
    } catch (e) {
        showLogin();
    }
}

$("loginForm").addEventListener("submit", async event => {
    event.preventDefault();

    try {
        const response = await fetch(BASE + "/api/login", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            credentials: "same-origin",
            body: JSON.stringify({
                username: $("loginUsername").value,
                password: $("loginPassword").value
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "ورود ناموفق بود");
        }

        csrfToken = data.csrf_token;
        $("loginPassword").value = "";
        $("loginError").textContent = "";
        showDashboard();
        await refreshAll();

    } catch (e) {
        $("loginError").textContent = e.message;
    }
});

$("logoutBtn").addEventListener("click", async () => {
    try {
        await api("/api/logout", {method: "POST"});
    } catch (e) {
        console.error(e);
    }

    csrfToken = "";
    showLogin();
});

document.querySelectorAll(".nav").forEach(button => {
    button.addEventListener("click", () => {
        document.querySelectorAll(".nav").forEach(x =>
            x.classList.remove("active")
        );

        button.classList.add("active");

        document.querySelectorAll(".page").forEach(x =>
            x.classList.add("hidden")
        );

        $(button.dataset.page).classList.remove("hidden");

        const titles = {
            overview: "داشبورد",
            users: "کاربران VPN",
            engine: "مدیریت موتور"
        };

        $("pageTitle").textContent = titles[button.dataset.page];

        if (button.dataset.page === "users") loadUsers();
        if (button.dataset.page === "engine") loadInbounds();
    });
});

async function refreshAll() {
    await Promise.all([
        loadStatus(),
        loadUsers(),
        loadInbounds()
    ]);
}

async function loadStatus() {
    try {
        const data = await api("/api/status");

        $("engineStatus").textContent = data.engine_status;
        $("engineStatus2").textContent = data.engine_status;
        $("userCount").textContent = data.user_count;
        $("cpu").textContent = data.cpu + "%";
        $("ram").textContent = data.ram + "%";
        $("os").textContent = data.os;
        $("ip").textContent = data.public_ip || "نامشخص";
        $("disk").textContent = data.disk_used + " / " + data.disk_total;
        $("engineMessage").textContent = data.message;

    } catch (e) {
        notify(e.message);
    }
}

async function loadUsers() {
    try {
        const data = await api("/api/users");
        currentUsers = data.users;

        $("userCount").textContent = currentUsers.length;

        $("usersTable").innerHTML = "";

        if (!currentUsers.length) {
            $("usersTable").innerHTML =
                '<tr><td colspan="6">هنوز کاربری ثبت نشده است.</td></tr>';
            return;
        }

        currentUsers.forEach(user => {
            const row = document.createElement("tr");

            const values = [
                user.username,
                user.uuid,
                user.inbound_tag,
                user.traffic_limit_gb == 0
                    ? "نامحدود"
                    : user.traffic_limit_gb + " GB",
                user.expires_at || "بدون انقضا"
            ];

            values.forEach((value, index) => {
                const td = document.createElement("td");
                td.textContent = value;
                row.appendChild(td);
            });

            const actions = document.createElement("td");

            const copy = document.createElement("button");
            copy.className = "copy-btn";
            copy.textContent = "کپی لینک";

            copy.onclick = () => {
                navigator.clipboard.writeText(user.vless_link)
                    .then(() => notify("لینک کپی شد"))
                    .catch(() => notify("کپی ناموفق بود"));
            };

            const remove = document.createElement("button");
            remove.className = "delete-btn";
            remove.textContent = "حذف";

            remove.onclick = () => deleteUser(user.uuid);

            actions.append(copy, remove);
            row.appendChild(actions);
            $("usersTable").appendChild(row);
        });

    } catch (e) {
        notify(e.message);
    }
}

async function loadInbounds() {
    try {
        const data = await api("/api/inbounds");

        $("inboundsList").innerHTML = "";
        $("inboundSelect").innerHTML = "";

        if (!data.inbounds.length) {
            $("inboundsList").textContent =
                "هیچ inbound از نوع VLESS پیدا نشد.";
            return;
        }

        data.inbounds.forEach(inbound => {
            const item = document.createElement("div");
            item.className = "inbound-item";
            item.textContent =
                inbound.tag + " | Port: " + inbound.listen_port +
                " | Users: " + inbound.user_count;

            $("inboundsList").appendChild(item);

            const option = document.createElement("option");
            option.value = inbound.tag;
            option.textContent =
                inbound.tag + " (" + inbound.listen_port + ")";

            $("inboundSelect").appendChild(option);
        });

    } catch (e) {
        notify(e.message);
    }
}

$("showAddUser").addEventListener("click", () => {
    $("addUserBox").classList.toggle("hidden");
});

$("addUserForm").addEventListener("submit", async event => {
    event.preventDefault();

    try {
        const data = await api("/api/users", {
            method: "POST",
            body: JSON.stringify({
                username: $("newUsername").value.trim(),
                inbound_tag: $("inboundSelect").value,
                flow: $("newFlow").value,
                traffic_limit_gb: Number($("newLimit").value),
                expires_at: $("newExpiry").value || null
            })
        });

        $("addUserForm").reset();
        $("newLimit").value = 0;

        notify("کاربر ساخته شد. UUID: " + data.user.uuid);

        $("addUserBox").classList.add("hidden");

        await loadUsers();
        await loadInbounds();

    } catch (e) {
        notify(e.message);
    }
});

async function deleteUser(uuid) {
    if (!confirm("آیا از حذف این کاربر مطمئن هستید؟")) return;

    try {
        await api("/api/users/" + encodeURIComponent(uuid), {
            method: "DELETE"
        });

        notify("کاربر حذف شد");
        await loadUsers();
        await loadInbounds();

    } catch (e) {
        notify(e.message);
    }
}

$("restartEngine").addEventListener("click", async () => {
    if (!confirm("آیا می‌خواهید sing-box مجدداً راه‌اندازی شود؟"))
        return;

    try {
        await api("/api/engine/restart", {method: "POST"});
        notify("درخواست راه‌اندازی مجدد انجام شد");
        await loadStatus();
    } catch (e) {
        notify(e.message);
    }
});

$("refreshInbounds").addEventListener("click", loadInbounds);

checkSession();