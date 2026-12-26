
(function () {
    "use strict";

    const menu = document.querySelector(".sidebar .menu");

    if (!menu) return;

    const items = Array.from(
        menu.querySelectorAll("[data-roles]")
    );

    function applyRole(user) {

        const role = user?.role || "";

        for (const item of items) {

            const allowed = item.dataset.roles.split(" ");

            let permitted = allowed.includes(role);

            const name = item.textContent.trim();
            const permissions = user?.permissions || {};

            if (name.includes("AI Asistan")) {
                permitted = permitted && permissions.use_ai === true;
            }

            if (name.includes("Ge\u00e7mi\u015f") && role !== "admin") {
                permitted = permitted && permissions.use_ai === true;
            }

            if (name.endsWith("Sat\u0131\u015f")) {
                permitted = permitted && (
                    permissions.create_sales === true ||
                    permissions.sales_financials === true
                );
            }


            item.hidden = !permitted;

            item.classList.toggle(
                "role-menu-denied",
                !permitted
            );
        }
    }

    menu.addEventListener("click", function (event) {

        const item = event.target.closest("[data-roles]");

        if (!item) return;

        if (
            item.hidden ||
            item.classList.contains("role-menu-denied")
        ) {
            event.preventDefault();
            event.stopImmediatePropagation();
        }

    }, true);

    Promise.resolve(window.eczaneSession)
        .then(applyRole)
        .catch(function () {
            applyRole(null);
        });

})();
