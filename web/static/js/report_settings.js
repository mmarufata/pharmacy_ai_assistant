
(function () {
    "use strict";

    let mounting = false;

    async function mount() {

        const saveButton = document.getElementById(
            "saveStockSettings"
        );

        if (!saveButton ||
            document.getElementById("reportSettingsPanel") ||
            mounting) return;

        mounting = true;

        try {

            const session = await window.eczaneSession;
            const user = session?.user || session;

            if (user?.role !== "admin") return;
            if (!saveButton.isConnected) return;

            const response = await fetch(
                "/api/settings",
                {cache: "no-store"}
            );

            const result = await response.json();

            if (!response.ok || !result.success) {
                throw new Error("Settings could not be loaded.");
            }

            if (!saveButton.isConnected) return;

            const panel = document.createElement("section");

            panel.id = "reportSettingsPanel";
            panel.className = "settings-card report-settings-panel";

            panel.innerHTML = `
                
<div class="settings-card-header">
    <span class="settings-icon">&#9636;</span>
    <div>
        <h3>Otomatik Raporlama</h3>
        <p>Raporlama ve ar\u015fivleme tercihlerini y\u00f6netin</p>
    </div>
</div>


                <p class="rs-description">
                    Raporlar otomatik olu\u015fturulur
                    ve rapor ge\u00e7mi\u015fine eklenir.
                </p>

                <div class="rs-options-grid">
<label class="rs-option">
                    <span>
                        <strong>Haftal\u0131k Rapor</strong>
                        <small>Her pazartesi, 08.00</small>
                    </span>
                    <input type="checkbox" id="rsWeekly">
                </label>

                <label class="rs-option">
                    <span>
                        <strong>Ayl\u0131k Rapor</strong>
                        <small>Her ay\u0131n ilk g\u00fcn\u00fc, 08.00</small>
                    </span>
                    <input type="checkbox" id="rsMonthly">
                </label>
</div>

                <p class="rs-description">
                    Saat dilimi: Europe/Istanbul
                </p>

                <p class="rs-notice">
                    Otomatik raporlar i\u00e7in zamanlay\u0131c\u0131
                    servisinin \u00e7al\u0131\u015fmas\u0131 gerekir.
                </p>

                <button type="button" id="rsSave">
                    Raporlama Ayarlar\u0131n\u0131 Kaydet
                </button>

                <div id="rsMessage" role="status"
                     aria-live="polite"></div>
            `;

            const host = document.getElementById("extraPage");

            if (!host || !host.contains(saveButton)) return;

            
            
            const systemCard = host.querySelector(
                ".settings-system-card"
            );

            if (systemCard) {
                systemCard.parentElement.insertBefore(
                    panel,
                    systemCard
                );
            } else {
                host.appendChild(panel);
            }

            const weekly = panel.querySelector("#rsWeekly");
            const monthly = panel.querySelector("#rsMonthly");
            const save = panel.querySelector("#rsSave");
            const message = panel.querySelector("#rsMessage");

            weekly.checked = result.settings.weeklyReport === true;
            monthly.checked = result.settings.monthlyReport === true;

            save.onclick = async function () {

                if (save.disabled) return;

                save.disabled = true;
                weekly.disabled = true;
                monthly.disabled = true;

                message.textContent = "Kaydediliyor...";

                try {

                    const response = await fetch("/api/settings", {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json"
                        },
                        body: JSON.stringify({
                            weeklyReport: weekly.checked,
                            monthlyReport: monthly.checked
                        })
                    });

                    const data = await response.json();

                    if (!response.ok || !data.success) {
                        throw new Error(
                            data.message || "Ayarlar kaydedilemedi."
                        );
                    }

                    weekly.checked =
                        data.settings.weeklyReport === true;

                    monthly.checked =
                        data.settings.monthlyReport === true;

                    try {
                        const cached = JSON.parse(
                            localStorage.getItem(
                                "eczaneAISettings"
                            ) || "{}"
                        );

                        localStorage.setItem(
                            "eczaneAISettings",
                            JSON.stringify({
                                ...cached,
                                ...data.settings
                            })
                        );
                    } catch (error) {
                        console.warn(error);
                    }

                    message.className = "rs-success";
                    message.textContent =
                        "Raporlama ayarlar\u0131 kaydedildi.";

                } catch (error) {

                    message.className = "rs-error";
                    message.textContent = error.message;

                } finally {

                    save.disabled = false;
                    weekly.disabled = false;
                    monthly.disabled = false;
                }
            };

        } catch (error) {

            console.error("Report settings:", error);

        } finally {

            mounting = false;
        }
    }

    function initialize() {

        const host = document.getElementById("extraPage");

        if (!host) return;

        const observer = new MutationObserver(mount);

        observer.observe(host, {
            childList: true,
            subtree: true
        });

        mount();
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded", initialize
        );
    } else {
        initialize();
    }
})();
