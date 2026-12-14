
(function () {
    "use strict";

    const rules = [
        {
            selector: "#addProductBtn, .edit-product-btn, .sale-refund-action",
            roles: ["admin", "pharmacist"]
        },
        {
            selector: ".delete-customer-btn, .delete-product-btn",
            roles: ["admin"]
        }
    ];

    let role = "";

    function allowed(rule) {
        return rule.roles.includes(role);
    }

    document.addEventListener("click", event => {

        if (!(event.target instanceof Element)) return;

        for (const rule of rules) {
            if (
                event.target.closest(rule.selector) &&
                !allowed(rule)
            ) {
                event.preventDefault();
                event.stopImmediatePropagation();
                return;
            }
        }

    }, true);

    Promise.resolve(window.eczaneSession)
        .then(user => {
            role = user?.role || "";

            document.documentElement.dataset.actionRole = role;
        })
        .catch(() => {
            role = "";
            document.documentElement.dataset.actionRole = "";
        });

})();
