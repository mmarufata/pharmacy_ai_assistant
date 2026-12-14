
(function () {
    "use strict";

    const esc = v => String(v ?? "").replace(
        /[&<>"']/g,
        c => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[c]
    );

    const money = v => Number(v || 0).toLocaleString(
        "tr-TR", {style: "currency", currency: "TRY"}
    );

    const num = v => Number(v || 0).toLocaleString("tr-TR");

    const dateLabel = v => v
        ? String(v).slice(0, 10).split("-").reverse().join(".")
        : "-";

    async function api(url, data) {
        const options = {cache: "no-store"};

        if (data !== undefined) {
            options.method = "POST";
            options.headers = {"Content-Type": "application/json"};
            options.body = JSON.stringify(data);
        }

        const response = await fetch(url, options);
        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.message || "Rapor islemi basarisiz.");
        }

        return result;
    }

    async function initMenu() {
        try {
            const session = await window.eczaneSession;
            const user = session?.user || session;
            const menu = document.getElementById("reportsMenu");

            if (menu && user?.role === "admin") {
                menu.hidden = false;
                menu.style.removeProperty("display");
            }
        } catch (error) {
            console.error(error);
        }
    }

    window.setupReportPage = async function (container) {
        const session = await window.eczaneSession;
        const user = session?.user || session;

        if (!container.isConnected) return;

        if (user?.role !== "admin") {
            container.textContent = "Y\u00f6netici yetkisi gereklidir.";
            return;
        }

        container.innerHTML = `
        <section class="report-page">
            <header class="rp-heading">
                <h2>Raporlar</h2>
                <p>Eczane y\u00f6netimi ve performans raporlar\u0131</p>
            </header>

            <div class="rp-periods">
                <button data-period="daily">
                    <strong>G\u00fcnl\u00fck Rapor</strong>
                    <span>Bug\u00fcn\u00fcn verileri</span>
                </button>
                <button data-period="weekly">
                    <strong>Haftal\u0131k Rapor</strong>
                    <span>Son 7 g\u00fcn</span>
                </button>
                <button data-period="monthly">
                    <strong>Ayl\u0131k Rapor</strong>
                    <span>Bu ay\u0131n verileri</span>
                </button>
            </div>

            <div class="rp-panel">
                <h3>\u00d6zel Tarih Aral\u0131\u011f\u0131</h3>
                <form id="rpForm" class="rp-form">
                    <label>Ba\u015flang\u0131\u00e7 Tarihi
                        <input id="rpStart" type="date" required>
                    </label>
                    <label>Biti\u015f Tarihi
                        <input id="rpEnd" type="date" required>
                    </label>
                    <button class="rp-primary" type="submit">
                        Rapor Olu\u015ftur
                    </button>
                </form>
            </div>

            <div class="rp-panel">
                <h3>Otomatik Raporlama Plan\u0131</h3>
                <div class="rp-schedules">
                    <div>
                        <strong>Haftal\u0131k Rapor</strong>
                        <p>Pazartesi, 08.00</p>
                        <small>\u00d6nceki takvim haftas\u0131</small>
                    </div>
                    <div>
                        <strong>Ayl\u0131k Rapor</strong>
                        <p>Ay\u0131n 1'i, 08.00</p>
                        <small>\u00d6nceki takvim ay\u0131</small>
                    </div>
                </div>
                <p class="rp-notice">
                    Zamanlay\u0131c\u0131 yap\u0131land\u0131r\u0131ld\u0131.
                    Canl\u0131 durum hen\u00fcz izlenemiyor.
                </p>
            </div>

            <div id="rpMessage" role="status" aria-live="polite"></div>
            <div id="rpDetails" hidden></div>

            <div class="rp-panel">
                <div class="rp-toolbar">
                    <h3>Rapor Ge\u00e7mi\u015fi</h3>
                    <button id="rpRefresh">Yenile</button>
                </div>
                <div class="rp-filters">
                    <input id="rpSearch" placeholder="Rapor ara...">
                    <select id="rpSource">
                        <option value="">T\u00fcm kaynaklar</option>
                        <option value="manual">Manuel</option>
                        <option value="scheduled">Otomatik</option>
                        <option value="legacy">Eski kay\u0131t</option>
                    </select>
                </div>
                <div class="rp-table-wrap">
                    <table class="rp-table">
                        <thead><tr>
                            <th>Rapor Ad\u0131</th>
                            <th>D\u00f6nem</th>
                            <th>Olu\u015fturulma</th>
                            <th>Kaynak</th>
                            <th>Durum</th>
                            <th>\u0130\u015flemler</th>
                        </tr></thead>
                        <tbody id="rpHistory"></tbody>
                    </table>
                </div>
            </div>
        </section>`;

        const root = container.querySelector(".report-page");
        const $ = id => root.querySelector("#" + id);

        let records = [];
        let busy = false;

        const today = new Date().toLocaleDateString(
            "sv-SE", {timeZone: "Europe/Istanbul"}
        );

        $("rpStart").value = today.slice(0, 8) + "01";
        $("rpEnd").value = today;
        $("rpStart").max = today;
        $("rpEnd").max = today;

        function message(text, error = false) {
            $("rpMessage").textContent = text;
            $("rpMessage").className = error
                ? "rp-error" : "rp-success";
        }

        function lock(value) {
            busy = value;
            root.querySelectorAll("button").forEach(
                b => b.disabled = value
            );
        }

        function links(id) {
            return `
                <a class="rp-pdf"
                   href="/api/reports/${Number(id)}/download/pdf">PDF</a>
                <a class="rp-excel"
                   href="/api/reports/${Number(id)}/download/xlsx">Excel</a>`;
        }

        function renderHistory() {
            const query = $("rpSearch").value.toLocaleLowerCase("tr-TR");
            const source = $("rpSource").value;

            const rows = records.filter(r =>
                (r.name + " " + (r.user_name || ""))
                    .toLocaleLowerCase("tr-TR").includes(query)
                && (!source ||
                    (r.generation_source || "legacy") === source)
            );

            $("rpHistory").innerHTML = rows.map(r => `
                <tr>
                    <td>
                        <strong>${esc(r.name)}</strong>
                        <small>${esc(r.user_name)}</small>
                    </td>
                    <td>${r.period_start
                        ? dateLabel(r.period_start) + " - "
                            + dateLabel(r.period_end)
                        : "-"}</td>
                    <td>${dateLabel(r.created_at)}</td>
                    <td>${esc({
                        manual: "Manuel",
                        scheduled: "Otomatik"
                    }[r.generation_source] || "Eski kay\u0131t")}</td>
                    <td>${esc(r.report_status === "completed"
                        ? "Tamamland\u0131" : r.report_status)}</td>
                    <td><div class="rp-actions">
                        ${r.downloadable
                            ? `<button class="rp-view"
                                data-view="${Number(r.report_id)}">
                                Detay</button>${links(r.report_id)}`
                            : "Ar\u015fiv verisi yok"}
                    </div></td>
                </tr>
            `).join("") || '<tr><td colspan="6">Rapor yok.</td></tr>';

            if (busy) lock(true);
        }

        async function loadHistory() {
            const result = await api("/api/reports/history");
            records = result.reports;
            renderHistory();
        }

        function renderDetails(record) {
            const d = record.report_data;
            const s = d.sales || {};
            const st = d.stock || {};
            const e = d.expiry || {};
            const rx = d.prescriptions || {};
            const f = d.prescription_finances || {};

            const metrics = [
                ["Toplam Ciro", money(s.revenue)],
                ["Tamamlanan Sat\u0131\u015f", num(s.completed_sales)],
                ["Sat\u0131lan Adet", num(s.total_quantity)],
                ["Stok De\u011feri", money(st.inventory_value)],
                ["Kritik Stok", num(st.critical_stock)],
                ["Yakla\u015fan SKT", num(e.expiring_soon)],
                ["Re\u00e7ete Say\u0131s\u0131", num(rx.total_prescriptions)],
                ["SGK Sim\u00fclasyonu", money(f.sgk_covered_amount)]
            ];

            $("rpDetails").innerHTML = `
                <div class="rp-panel">
                    <div class="rp-toolbar">
                        <h3>${esc(record.name)}</h3>
                        <button id="rpClose">Kapat</button>
                    </div>

                    <div class="rp-metrics">
                        ${metrics.map(([label, value]) => `
                            <div>
                                <small>${label}</small>
                                <strong>${esc(value)}</strong>
                            </div>`).join("")}
                    </div>

                    <p class="rp-notice">
                        Stok ve SKT: ${dateLabel(d.snapshot_date)}.
                        SGK tutarlar\u0131 sim\u00fclasyondur,
                        ger\u00e7ek tahsilat de\u011fildir.
                        Re\u00e7eteler kay\u0131t tarihine g\u00f6re
                        grupland\u0131r\u0131l\u0131r.
                        Durumlar rapor olu\u015fturma an\u0131na aittir.
                    </p>

                    <h3>En \u00c7ok Sat\u0131lan \u00dcr\u00fcnler</h3>
                    <div class="rp-table-wrap">
                        <table class="rp-table">
                            <thead><tr>
                                <th>\u00dcr\u00fcn</th>
                                <th>Adet</th>
                                <th>Ciro</th>
                            </tr></thead>
                            <tbody>
                                ${(d.top_products || []).map(r => `
                                    <tr>
                                        <td>${esc(r.product_name)}</td>
                                        <td>${num(r.quantity)}</td>
                                        <td>${money(r.revenue)}</td>
                                    </tr>`).join("") ||
                                    '<tr><td colspan="3">Kayit yok</td></tr>'}
                            </tbody>
                        </table>
                    </div>

                    <h3>Personel Raporu</h3>
                    <div class="rp-table-wrap">
                        <table class="rp-table">
                            <thead><tr>
                                <th>Personel</th>
                                <th>Sat\u0131\u015f</th>
                                <th>Ciro</th>
                                <th>Re\u00e7ete</th>
                                <th>Tamamlanan</th>
                            </tr></thead>
                            <tbody>
                                ${(d.personnel || []).map(r => `
                                    <tr>
                                        <td>${esc(r.user_name)}</td>
                                        <td>${num(r.sale_count)}</td>
                                        <td>${money(r.revenue)}</td>
                                        <td>${num(r.prescription_count)}</td>
                                        <td>${num(r.completed_prescriptions)}</td>
                                    </tr>`).join("")}
                            </tbody>
                        </table>
                    </div>

                    <div class="rp-actions">
                        ${links(record.report_id)}
                    </div>
                </div>`;

            $("rpDetails").hidden = false;
            $("rpClose").onclick = () => $("rpDetails").hidden = true;
        }

        async function generate(period, dates = {}) {
            if (busy) return;
            lock(true);
            message("Rapor olu\u015fturuluyor...");

            let saved = false;

            try {
                const result = await api(
                    "/api/reports/generate", {period, ...dates}
                );

                saved = true;
                await loadHistory();

                const detail = await api(
                    "/api/reports/" + result.report_id
                );

                renderDetails(detail.report);
                message("Rapor olu\u015fturuldu ve ar\u015fivlendi.");

            } catch (error) {
                message(saved
                    ? "Rapor kaydedildi. G\u00f6r\u00fcnt\u00fclemek i\u00e7in yenileyin."
                    : error.message, true);
            } finally {
                lock(false);
            }
        }

        root.querySelectorAll("[data-period]").forEach(b => {
            b.onclick = () => generate(b.dataset.period);
        });

        $("rpForm").onsubmit = event => {
            event.preventDefault();

            const start = $("rpStart").value;
            const end = $("rpEnd").value;

            if (!start || !end || start > end || end > today) {
                message("Ge\u00e7erli bir tarih aral\u0131\u011f\u0131 se\u00e7in.", true);
                return;
            }

            generate("custom", {
                start_date: start, end_date: end
            });
        };

        $("rpSearch").oninput = renderHistory;
        $("rpSource").onchange = renderHistory;

        $("rpRefresh").onclick = async () => {
            if (busy) return;
            lock(true);
            try {
                await loadHistory();
                message("Rapor ge\u00e7mi\u015fi g\u00fcncellendi.");
            } catch (error) {
                message(error.message, true);
            } finally {
                lock(false);
            }
        };

        $("rpHistory").onclick = async event => {
            const button = event.target.closest("[data-view]");
            if (!button || busy) return;

            lock(true);
            try {
                const result = await api(
                    "/api/reports/" + button.dataset.view
                );
                renderDetails(result.report);
            } catch (error) {
                message(error.message, true);
            } finally {
                lock(false);
            }
        };

        lock(true);
        try {
            await loadHistory();
        } catch (error) {
            message(error.message, true);
        } finally {
            lock(false);
        }
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initMenu);
    } else {
        initMenu();
    }
})();
