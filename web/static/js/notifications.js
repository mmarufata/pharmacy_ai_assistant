
(function () {
    "use strict";

    const trigger = document.getElementById("notificationTrigger");
    const panel = document.getElementById("notificationPanel");
    const count = document.getElementById("notificationCount");
    const content = document.getElementById("ncContent");
    const refresh = document.getElementById("ncRefresh");
    const close = document.getElementById("ncClose");

    if (!trigger || !panel) return;

    let busy = false;

    function daysUntil(value) {
        if (!value) return null;

        const match = String(value).match(
            /^(\d{4})-(\d{2})-(\d{2})/
        );

        if (!match) return null;

        const now = new Date();

        const today = Date.UTC(
            now.getFullYear(),
            now.getMonth(),
            now.getDate()
        );

        const expiry = Date.UTC(
            Number(match[1]),
            Number(match[2]) - 1,
            Number(match[3])
        );

        return Math.round((expiry - today) / 86400000);
    }

    function addGroup(title, rows, tone) {
        if (!rows.length) return;

        const group = document.createElement("details");
        group.className = "nc-group " + tone;

        const summary = document.createElement("summary");
        summary.textContent = title + " (" + rows.length + ")";
        group.appendChild(summary);

        for (const item of rows) {
            const row = document.createElement("div");
            row.className = "nc-product";

            const name = document.createElement("strong");
            name.textContent = item.name;

            const detail = document.createElement("small");
            detail.textContent = item.detail;

            row.append(name, detail);
            group.appendChild(row);
        }

        content.appendChild(group);
    }

    async function load() {
        if (busy) return;

        busy = true;
        refresh.disabled = true;

        try {
            const responses = await Promise.all([
                fetch("/api/products", {cache: "no-store"}),
                fetch("/api/settings", {cache: "no-store"})
            ]);

            if (responses.some(r => !r.ok)) {
                throw new Error("API request failed");
            }

            const [productData, settingData] =
                await Promise.all(responses.map(r => r.json()));

            const products = Array.isArray(productData)
                ? productData : productData.products;

            if (!Array.isArray(products) ||
                !settingData.success ||
                !settingData.settings) {
                throw new Error("Invalid API response");
            }

            const warningDays = Number(
                settingData.settings.expiryWarningDays
            );

            if (![7, 15, 30, 60].includes(warningDays)) {
                throw new Error("Invalid expiry setting");
            }

            const critical = [];
            const expired = [];
            const expiring = [];

            for (const product of products) {

                if (product.is_active === false) continue;

                const name = String(product.name || "");
                const stock = Number(
                    product.stock_quantity ?? product.stock
                );
                const minimum = Number(product.min_stock_level);

                if (!Number.isFinite(stock) ||
                    !Number.isFinite(minimum)) {
                    throw new Error("Invalid product stock data");
                }

                if (stock <= minimum) {
                    critical.push({
                        name,
                        detail: stock === 0
                            ? "Stok t\u00fckendi"
                            : "Stok: " + stock +
                              " / Minimum: " + minimum
                    });
                }

                const days = daysUntil(product.expiry_date);

                if (days !== null && days < 0) {
                    expired.push({
                        name,
                        detail: Math.abs(days) +
                            " g\u00fcn \u00f6nce SKT doldu"
                    });
                } else if (days !== null && days <= warningDays) {
                    expiring.push({
                        name,
                        detail: days === 0
                            ? "SKT bug\u00fcn doluyor"
                            : days + " g\u00fcn kald\u0131"
                    });
                }
            }

            content.replaceChildren();

            addGroup(
                "SKT ge\u00e7mi\u015f",
                expired,
                "nc-danger"
            );

            addGroup(
                "Kritik stok",
                critical,
                "nc-danger"
            );

            addGroup(
                "SKT yakla\u015f\u0131yor",
                expiring,
                "nc-warning"
            );

            const total = critical.length +
                expired.length + expiring.length;

            count.textContent = String(total);
            count.hidden = total === 0;

            if (!total) {
                content.textContent =
                    "G\u00fcncel uyar\u0131 bulunmuyor.";
            }

        } catch (error) {
            console.error("Notification error:", error);

            count.hidden = true;

            content.textContent =
                "Bildirimler al\u0131namad\u0131. Tekrar deneyin.";

        } finally {
            busy = false;
            refresh.disabled = false;
        }
    }

    function setOpen(open) {
        panel.hidden = !open;
        trigger.setAttribute("aria-expanded", String(open));

        if (open) load();
    }

    trigger.addEventListener("click", () => {
        setOpen(panel.hidden);
    });

    close.addEventListener("click", () => {
        setOpen(false);
        trigger.focus();
    });

    refresh.addEventListener("click", load);

    document.addEventListener("click", event => {
        if (!event.target.closest(".notification-wrapper")) {
            setOpen(false);
        }
    });

    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !panel.hidden) {
            setOpen(false);
            trigger.focus();
        }
    });

    document.addEventListener(
        "eczane-settings-updated",
        load
    );

    window.addEventListener("focus", load);

    Promise.resolve(window.eczaneSession)
        .then(user => {
            if (user) {
                load();
                setInterval(() => {
                    if (!document.hidden) load();
                }, 60000);
            }
        });

})();
