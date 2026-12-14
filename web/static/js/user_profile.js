
(function () {
    "use strict";

    const root = document.getElementById("userProfile");
    const trigger = document.getElementById("profileTrigger");
    const dropdown = document.getElementById("profileDropdown");
    const logout = document.getElementById("profileLogout");

    if (!root || !trigger || !dropdown || !logout) return;

    const roles = {
        admin: "Y\u00f6netici",
        pharmacist: "Eczac\u0131",
        staff: "Personel"
    };

    function closeMenu() {
        dropdown.hidden = true;
        trigger.setAttribute("aria-expanded", "false");
    }

    trigger.addEventListener("click", function () {
        dropdown.hidden = !dropdown.hidden;

        trigger.setAttribute(
            "aria-expanded",
            String(!dropdown.hidden)
        );
    });

    document.addEventListener("click", function (event) {
        if (!root.contains(event.target)) closeMenu();
    });

    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && !dropdown.hidden) {
            closeMenu();
            trigger.focus();
        }
    });

    Promise.resolve(window.eczaneSession).then(function (user) {
        if (!user) {
            document.getElementById("profileRole").textContent =
                "Oturum bilgisi al\u0131namad\u0131";
            return;
        }

        const first = String(user.first_name || "");
        const last = String(user.last_name || "");
        const role = roles[user.role] || "Kullan\u0131c\u0131";

        document.getElementById("profileInitials").textContent =
            (first.charAt(0) + last.charAt(0))
                .toLocaleUpperCase("tr-TR") || "E";

        document.getElementById("profileName").textContent =
            (first + " " + last).trim();

        document.getElementById("profileRole").textContent = role;

        document.getElementById("profileEmail").textContent =
            user.email || "";

        document.getElementById("profilePermission").textContent =
            role + " yetkisi";
    });

    logout.addEventListener("click", async function () {
        if (logout.disabled) return;

        logout.disabled = true;

        try {
            await window.eczaneLogout();
        } finally {
            logout.disabled = false;
        }
    });

})();
