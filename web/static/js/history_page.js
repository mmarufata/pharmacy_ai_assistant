
(function () {
    "use strict";

    const labels = {
        login: "Kullan\u0131c\u0131 giri\u015fi",
        logout: "Kullan\u0131c\u0131 \u00e7\u0131k\u0131\u015f\u0131",

        product_created: "\u00dcr\u00fcn ekleme",
        product_updated: "\u00dcr\u00fcn d\u00fczenleme",
        product_deleted: "\u00dcr\u00fcn silme",
        product_deactivated: "\u00dcr\u00fcn pasifle\u015ftirme",

        sale_created: "Sat\u0131\u015f olu\u015fturma",
        sale_refunded: "Sat\u0131\u015f iadesi",

        customer_created: "M\u00fc\u015fteri ekleme",
        customer_updated: "M\u00fc\u015fteri d\u00fczenleme",
        customer_deleted: "M\u00fc\u015fteri silme",

        prescription_created: "Re\u00e7ete olu\u015fturma",
        prescription_completed: "Re\u00e7ete tamamlama",
        prescription_cancelled: "Re\u00e7ete iptali",

        staff_created: "Personel ekleme",
        staff_updated: "Personel d\u00fczenleme",
        staff_activated: "Hesap aktifle\u015ftirme",
        staff_deactivated: "Hesap pasifle\u015ftirme",

        unauthorized_access: "Yetkisiz eri\u015fim",
        mcp_query_ok: "Ba\u015far\u0131l\u0131 MCP sorgusu",
        mcp_query_blocked: "Engellenen MCP sorgusu",
        mcp_query_error: "MCP sorgu hatas\u0131",
        mcp_query_timeout: "MCP zaman a\u015f\u0131m\u0131",
        mcp_get_database_schema: "Veritaban\u0131 \u015femas\u0131",
        mcp_get_database_statistics: "Veritaban\u0131 istatistikleri",
        mcp_get_table_info: "Tablo bilgisi",
        mcp_get_table_info_blocked: "Engellenen tablo eri\u015fimi",

        success: "Ba\u015far\u0131l\u0131",
        completed: "Tamamland\u0131",
        failed: "Ba\u015far\u0131s\u0131z",
        error: "Hata",
        blocked: "Engellendi",
        pending: "Bekliyor",
        timeout: "Zaman a\u015f\u0131m\u0131"
    };

    function label(value) {
        return labels[value] || value || "-";
    }

    function escape(value) {
        return String(value ?? "-").replace(
            /[&<>"']/g,
            ch => ({
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#39;"
            })[ch]
        );
    }

    function description(value) {
        return String(value || "-")
            .replace(/^Product #/, "\u00dcr\u00fcn #")
            .replace(/^Customer #/, "M\u00fc\u015fteri #")
            .replace(/^Prescription #/, "Re\u00e7ete #")
            .replace(/^Sale #/, "Sat\u0131\u015f #")
            .replace(/^Refund #/, "\u0130ade #")
            .replace(/^User #/, "Personel #");
    }

    function tone(value) {

        value = String(value || "");

        if (/blocked|error|failed|cancelled|deleted|unauthorized|deactivated|refunded/.test(value)) {
            return "danger";
        }

        if (/timeout|pending/.test(value)) {
            return "warning";
        }

        if (/completed|activated|success|_ok$/.test(value)) {
            return "positive";
        }

        return "neutral";
    }

    function formatDate(value) {

        if (!value) return "-";

        const parts = String(value).split(" ");

        if (!parts[0]) return "-";

        return parts[0].split("-").reverse().join(".")
            + " " + (parts[1] || "");
    }

    async function api(url) {

        const response = await fetch(url, {
            cache: "no-store"
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message || "Kay\u0131tlar getirilemedi."
            );
        }

        return data;
    }

    Promise.resolve(window.eczaneSession).then(user => {

        const menu = document.getElementById("historyMenu");

        if (menu && user) {
            menu.hidden = false;
        }
    }).catch(() => {});


    window.setupHistoryPage = async function (container) {

        container.innerHTML = `
            <section class="history-page">
                <div class="history-heading">
                    <div>
                        <h2>Ge&ccedil;mi&#351; ve Kay&#305;tlar</h2>
                        <p>
                            Sistem hareketlerini ve sorgu
                            ge&ccedil;mi&#351;ini takip edin.
                        </p>
                    </div>

                    <button id="historyRefresh"
                            class="history-refresh">
                        Yenile
                    </button>
                </div>

                <div id="historyTabs" class="history-tabs">
                    <button data-tab="audit" hidden>
                        &#304;&#351;lem Ge&ccedil;mi&#351;i
                    </button>

                    <button data-tab="queries">
                        AI Sorgu Ge&ccedil;mi&#351;i
                    </button>
                </div>

                <div id="historyStats"
                     class="history-stats"></div>

                <div class="history-panel">

                    <div class="history-filters">

                        <input id="historySearch"
                               type="search"
                               aria-label="Kayit ara"
                               placeholder="Kay&#305;tlarda ara...">

                        <select id="historyUser"
                                aria-label="Personel filtresi">
                            <option value="">
                                T&uuml;m personeller
                            </option>
                        </select>

                        <select id="historyType"
                                aria-label="Islem filtresi">
                            <option value="">
                                T&uuml;m i&#351;lemler
                            </option>
                        </select>

                    </div>

                    <p class="history-filter-note">
                        Filtreler mevcut sayfadaki kay&#305;tlara uygulan&#305;r.
                    </p>

                    <div id="historyMessage"
                         role="status"></div>

                    <div class="history-table-wrap">

                        <table class="history-table">
                            <thead id="historyHead"></thead>
                            <tbody id="historyBody"></tbody>
                        </table>

                    </div>

                    <div class="history-footer">

                        <span id="historyCount"></span>

                        <div class="history-pagination">

                            <button id="historyPrevious">
                                &larr; &Ouml;nceki
                            </button>

                            <span id="historyPageNumber">1</span>

                            <button id="historyNext">
                                Sonraki &rarr;
                            </button>

                        </div>
                    </div>
                </div>
            </section>
        `;

        const root = container.querySelector(".history-page");
        const el = id => root.querySelector("#" + id);

        const user = await Promise.resolve(window.eczaneSession);

        if (!root.isConnected) return;

        if (!user) {
            el("historyMessage").textContent =
                "Oturum bilgisi al\u0131namad\u0131.";
            return;
        }

        const isAdmin = user.role === "admin";

        let tab = isAdmin ? "audit" : "queries";
        let page = 1;
        let total = 0;
        let records = [];
        let busy = false;

        const limit = 50;

        root.querySelector('[data-tab="audit"]').hidden =
            !isAdmin;

        el("historyUser").hidden = !isAdmin;

        function stat(title, value, style = "") {

            return `
                <div class="history-stat ${style}">
                    <span>${escape(title)}</span>
                    <strong>${escape(value)}</strong>
                </div>
            `;
        }

        function setBusy(value) {

            busy = value;

            el("historyRefresh").disabled = value;

            root.querySelectorAll("[data-tab]").forEach(
                button => button.disabled = value
            );

            el("historyPrevious").disabled =
                value || page <= 1;

            el("historyNext").disabled =
                value || page * limit >= total;
        }

        function fillFilters() {

            const users = new Map();
            const types = new Set();

            records.forEach(row => {

                users.set(
                    String(row.user_id ?? "system"),
                    row.user_name || "Sistem"
                );

                types.add(
                    tab === "audit"
                        ? row.action_type
                        : row.query_status
                );
            });

            el("historyUser").innerHTML =
                '<option value="">T&uuml;m personeller</option>'
                + [...users].map(([id, name]) =>
                    `<option value="${escape(id)}">
                        ${escape(name)}
                     </option>`
                ).join("");

            el("historyType").innerHTML =
                '<option value="">T&uuml;m kay&#305;tlar</option>'
                + [...types].sort().map(type =>
                    `<option value="${escape(type)}">
                        ${escape(label(type))}
                     </option>`
                ).join("");
        }

        function render() {

            const search = el("historySearch").value
                .trim().toLocaleLowerCase("tr-TR");

            const selectedUser = el("historyUser").value;
            const selectedType = el("historyType").value;

            const filtered = records.filter(row => {

                const type = tab === "audit"
                    ? row.action_type
                    : row.query_status;

                const content = tab === "audit"
                    ? description(row.action_description)
                    : row.question;

                const searchable = [
                    row.user_name,
                    label(type),
                    content,
                    formatDate(row.created_at)
                ].join(" ").toLocaleLowerCase("tr-TR");

                return (
                    (!search || searchable.includes(search))
                    && (!selectedUser ||
                        String(row.user_id ?? "system")
                            === selectedUser)
                    && (!selectedType || type === selectedType)
                );
            });

            el("historyHead").innerHTML = tab === "audit"
                ? `<tr>
                    <th>Tarih / Saat</th>
                    <th>Personel</th>
                    <th>&#304;&#351;lem T&uuml;r&uuml;</th>
                    <th>A&ccedil;&#305;klama</th>
                   </tr>`
                : `<tr>
                    <th>Tarih / Saat</th>
                    <th>Personel</th>
                    <th>Soru</th>
                    <th>Durum</th>
                    <th>S&uuml;re</th>
                   </tr>`;

            el("historyBody").innerHTML =
                filtered.map(row => {

                    const date = escape(
                        formatDate(row.created_at)
                    );

                    const name = escape(
                        row.user_name || "Sistem"
                    );

                    if (tab === "audit") {

                        return `<tr>
                            <td>${date}</td>
                            <td>${name}</td>
                            <td>
                                <span class="history-badge ${tone(row.action_type)}">
                                    ${escape(label(row.action_type))}
                                </span>
                            </td>
                            <td>
                                ${escape(description(row.action_description))}
                            </td>
                        </tr>`;
                    }

                    return `<tr>
                        <td>${date}</td>
                        <td>${name}</td>
                        <td>${escape(row.question)}</td>
                        <td>
                            <span class="history-badge ${tone(row.query_status)}">
                                ${escape(label(row.query_status))}
                            </span>
                        </td>
                        <td>
                            ${row.execution_time_ms == null
                                ? "-"
                                : escape(row.execution_time_ms) + " ms"}
                        </td>
                    </tr>`;

                }).join("") || `
                    <tr>
                        <td colspan="${tab === "audit" ? 4 : 5}"
                            class="history-empty">
                            Kay&#305;t bulunamad&#305;.
                        </td>
                    </tr>
                `;

            el("historyCount").textContent =
                filtered.length + " g\u00f6sterilen / "
                + total + " toplam kay\u0131t";

            el("historyPageNumber").textContent =
                page + " / " + Math.max(
                    1, Math.ceil(total / limit)
                );
        }

        async function load() {

            if (busy) return;

            setBusy(true);

            el("historyMessage").textContent =
                "Kay\u0131tlar y\u00fckleniyor...";

            root.querySelectorAll("[data-tab]").forEach(
                button => button.classList.toggle(
                    "active", button.dataset.tab === tab
                )
            );

            try {

                const result = await api(
                    "/api/history/" + tab
                    + "?page=" + page
                    + "&limit=" + limit
                );

                if (!root.isConnected) return;

                if (tab === "audit") {

                    records = result.logs || [];
                    total = Number(result.stats.total);

                    el("historyStats").innerHTML =
                        stat(
                            "Toplam i\u015flem",
                            total
                        )
                        + stat(
                            "Bug\u00fcnk\u00fc i\u015flemler",
                            result.stats.today,
                            "blue"
                        )
                        + stat(
                            "G\u00fcvenlik uyar\u0131lar\u0131",
                            result.stats.security_alerts,
                            "red"
                        );

                } else {

                    records = result.queries || [];
                    total = Number(result.total);

                    el("historyStats").innerHTML =
                        stat("Toplam sorgu", total)
                        + stat(
                            "Bu sayfadaki sorgular",
                            records.length,
                            "blue"
                        );
                }

                el("historyMessage").textContent = "";

                fillFilters();
                render();

            } catch (error) {

                if (!root.isConnected) return;

                records = [];
                total = 0;

                el("historyStats").innerHTML = "";
                el("historyMessage").textContent =
                    error.message;

                fillFilters();
                render();

            } finally {

                setBusy(false);
            }
        }

        el("historyTabs").addEventListener("click", event => {

            const button = event.target.closest("[data-tab]");

            if (!button || busy) return;

            if (button.dataset.tab === "audit" && !isAdmin) {
                return;
            }

            tab = button.dataset.tab;
            page = 1;

            el("historySearch").value = "";

            load();
        });

        el("historySearch").addEventListener("input", render);
        el("historyUser").addEventListener("change", render);
        el("historyType").addEventListener("change", render);

        el("historyRefresh").onclick = () => {
            page = 1;
            load();
        };

        el("historyPrevious").onclick = () => {

            if (!busy && page > 1) {
                page--;
                load();
            }
        };

        el("historyNext").onclick = () => {

            if (!busy && page * limit < total) {
                page++;
                load();
            }
        };

        await load();
    };

})();
