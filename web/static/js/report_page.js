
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


            <div class="rp-panel">
                <div class="rp-actions">
                    <button id="rpStandardTab" class="rp-primary">
                        Standart Raporlar
                    </button>
                    <button id="rpAiTab">
                        AI Raporlama
                    </button>
                </div>
            </div>

            <div id="rpAiPanel" style="display:none">
                <div class="rp-panel">
                    <div class="rp-toolbar">
                        <h3>AI Raporlama</h3>
                        <strong>Gemini</strong>
                    </div>

                    <p>Dogal dilde rapor isteginizi yazin.</p>

                    <form id="aiReportForm">
                        <textarea id="aiReportRequest"
                            rows="4"
                            maxlength="2000"
                            required
                            style="width:100%;padding:14px;
                            border:1px solid #dce5d7;
                            border-radius:10px;
                            font:inherit;resize:vertical"
                            placeholder="Son 30 g\u00fcnl\u00fck sat\u0131\u015flar\u0131 analiz et..."></textarea>

                        <button class="rp-primary" type="submit"
                            style="margin-top:12px">
                            AI Rapor Olu\u015ftur
                        </button>
                    </form>

                    <div id="aiReportMessage"
                        role="status" aria-live="polite"
                        style="margin-top:12px"></div>
                </div>

                <div id="aiReportResult"></div>
                <div class="rp-panel">
                    <div class="rp-toolbar">
                        <h3>AI Rapor Ge\u00e7mi\u015fi</h3>
                        <button id="aiReportRefresh">Yenile</button>
                    </div>
                    <div id="aiReportHistory"></div>
                </div>

            </div>

            <div id="rpStandardPanel">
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


        $("rpStandardTab").onclick = () => {
            $("rpStandardPanel").style.display = "";
            $("rpAiPanel").style.display = "none";
            $("rpStandardTab").classList.add("rp-primary");
            $("rpAiTab").classList.remove("rp-primary");
        };

        $("rpAiTab").onclick = () => {
            $("rpStandardPanel").style.display = "none";
            $("rpAiPanel").style.display = "";
            $("rpAiTab").classList.add("rp-primary");
            $("rpStandardTab").classList.remove("rp-primary");
            refreshAIHistory();
        };

        function aiReportText(value) {
            if (value == null) return "-";
            if (Array.isArray(value)) {
                return value.map(aiReportText).join("\n");
            }
            if (typeof value === "object") {
                return Object.entries(value)
                    .map(([k,v]) => k + ": " + aiReportText(v))
                    .join("\n");
            }
            return String(value);
        }

        function drawAIChart(canvas, kind, labels, values) {
            const ctx = canvas.getContext("2d");

            canvas.width = 720;
            canvas.height = 300;

            const colors = [
                "#245940", "#54866c", "#82aa91",
                "#bdcfbe", "#b99452", "#60859b"
            ];

            if (kind === "pie") {
                if (values.some(v => v < 0)) return;

                const total = values.reduce((a,b) => a+b, 0);
                if (!total) return;

                let angle = -Math.PI / 2;

                values.forEach((value,i) => {
                    const end = angle + value / total * 2 * Math.PI;

                    ctx.beginPath();
                    ctx.moveTo(150,150);
                    ctx.arc(150,150,110,angle,end);
                    ctx.closePath();
                    ctx.fillStyle = colors[i % colors.length];
                    ctx.fill();

                    ctx.fillRect(310,20+i*21,12,12);
                    ctx.fillStyle = "#374151";
                    ctx.font = "12px sans-serif";
                    ctx.fillText(
                        labels[i].slice(0,30) + ": " +
                        (100*value/total).toFixed(1) + "%",
                        330,31+i*21
                    );
                    angle = end;
                });
                return;
            }

            const min = Math.min(0,...values);
            const max = Math.max(0,...values);
            const range = max-min || 1;

            const left = 55;
            const top = 30;
            const height = 205;
            const step = 630 / values.length;

            const y = value =>
                top + (max-value)/range*height;

            ctx.strokeStyle = "#aebdb3";
            ctx.beginPath();
            ctx.moveTo(left,y(0));
            ctx.lineTo(690,y(0));
            ctx.stroke();

            if (kind === "line") {
                ctx.beginPath();
                ctx.strokeStyle = "#245940";
                ctx.lineWidth = 2;

                values.forEach((value,i) => {
                    const x = left+step*(i+0.5);
                    if (i === 0) ctx.moveTo(x,y(value));
                    else ctx.lineTo(x,y(value));
                });

                ctx.stroke();
            }

            values.forEach((value,i) => {
                const x = left+step*(i+0.5);
                ctx.fillStyle = "#397657";

                if (kind === "bar") {
                    ctx.fillRect(
                        x-step*0.3,
                        Math.min(y(value),y(0)),
                        step*0.6,
                        Math.max(1,Math.abs(y(value)-y(0)))
                    );
                } else {
                    ctx.beginPath();
                    ctx.arc(x,y(value),4,0,Math.PI*2);
                    ctx.fill();
                }

                ctx.font = "11px sans-serif";
                ctx.fillStyle = "#374151";
                ctx.textAlign = "center";
                ctx.fillText(String(Math.round(value*100)/100),
                    x,Math.max(12,y(value)-8));

                ctx.fillText(
                    labels[i].slice(0,10),
                    x,260
                );
            });
        }

        function renderAIReport(report) {
            const target = $("aiReportResult");
            target.replaceChildren();

            const heading = document.createElement("div");
            heading.className = "rp-panel";

            heading.innerHTML = `
                <h2>${esc(report.title || "AI Raporu")}</h2>
                <p>Gemini | ${esc(report.generated_at || "")}</p>
                <p>${esc(report.successful_sections || 0)} /
                    ${esc(report.total_sections || 0)}
                    b\u00f6l\u00fcm tamamland\u0131.</p>
            `;
            target.appendChild(heading);
            const reportId = Number(report.report_id);

            if (Number.isSafeInteger(reportId) && reportId > 0) {
                heading.insertAdjacentHTML("beforeend", `
                    <div class="rp-actions" style="margin-top:12px">
                        <a class="rp-pdf"
                            href="/api/reports/ai/${reportId}/download/pdf">
                            PDF \u0130ndir
                        </a>
                        <a class="rp-excel"
                            href="/api/reports/ai/${reportId}/download/xlsx">
                            Excel \u0130ndir
                        </a>
                    </div>
                `);
            }


            const sections = Array.isArray(report.sections)
                ? report.sections : [];

            sections.forEach(section => {
                const data = section.result || section.data || section;

                const columns = data.columns || section.columns || [];
                const rows = data.rows || section.rows || [];

                const box = document.createElement("div");
                box.className = "rp-panel";

                box.innerHTML = `
                    <h3>${esc(section.title || section.name || "Rapor")}</h3>
                    <p>${esc(section.description || section.message || "")}</p>
                `;

                if (Array.isArray(columns) &&
                    Array.isArray(rows) && columns.length) {

                    box.innerHTML += `
                        <div class="rp-table-wrap">
                            <table class="rp-table">
                                <thead><tr>
                                    ${columns.map(c =>
                                        `<th>${esc(c)}</th>`).join("")}
                                </tr></thead>
                                <tbody>
                                    ${rows.map(r => `<tr>${
                                        columns.map((c,i) => {
                                            const value = Array.isArray(r)
                                                ? r[i] : r[c];
                                            return `<td>${esc(value ?? "-")}</td>`;
                                        }).join("")
                                    }</tr>`).join("")}
                                </tbody>
                            </table>
                        </div>
                    `;

                    const kind = section.chart_type ||
                        section.chart?.type ||
                        section.chart || "none";

                    if (["bar","line","pie"].includes(kind) &&
                        columns.length >= 2 && rows.length) {

                        const prepared = rows.map(r =>
                            Array.isArray(r)
                                ? r : columns.map(c => r[c])
                        );

                        const numericIndex = columns.findIndex(
                            (_,i) => i > 0 &&
                            prepared.every(r =>
                                r[i] !== null &&
                                r[i] !== "" &&
                                Number.isFinite(Number(r[i]))
                            )
                        );

                        if (numericIndex > 0 &&
                            (kind !== "pie" || prepared.length <= 12)) {

                            const subset = prepared.slice(0,12);
                            const values = subset.map(
                                r => Number(r[numericIndex])
                            );

                            const valid = kind !== "pie" ||
                                (values.every(v => v >= 0) &&
                                 values.some(v => v > 0));

                            if (valid) {
                                const label = document.createElement("p");
                                label.textContent =
                                    columns[numericIndex] +
                                    " | " + subset.length +
                                    "/" + prepared.length + " kayit";
                                box.appendChild(label);

                                const canvas = document.createElement("canvas");
                                canvas.style.cssText =
                                    "width:100%;max-width:720px";
                                box.appendChild(canvas);

                                drawAIChart(
                                    canvas,
                                    kind,
                                    subset.map(r => String(r[0] ?? "-")),
                                    values
                                );
                            }
                        }
                    }
                }

                target.appendChild(box);
            });

            if (report.analysis) {
                const labels = {
                    executive_summary: "Y\u00f6netici \u00d6zeti",
                    summary: "\u00d6zet",
                    findings: "Bulgular",
                    key_findings: "Temel Bulgular",
                    recommendations: "\u00d6neriler",
                    limitations: "S\u0131n\u0131rl\u0131l\u0131klar",
                    conclusion: "Sonu\u00e7"
                };

                const analysis = document.createElement("div");
                analysis.className = "rp-panel";
                const values =
                    typeof report.analysis === "object"
                        ? Object.entries(report.analysis)
                        : [["summary",report.analysis]];

                analysis.innerHTML = values.map(([key,value]) => `
                    <h3>${esc(labels[key] || key)}</h3>
                    <p style="white-space:pre-wrap">${
                        esc(aiReportText(value))
                    }</p>
                `).join("");

                target.appendChild(analysis);
            }
        }

        $("aiReportForm").onsubmit = async event => {
            event.preventDefault();

            if (busy) return;

            const requestText = $("aiReportRequest").value.trim();
            if (!requestText) return;

            lock(true);
            $("aiReportResult").replaceChildren();

            $("aiReportMessage").textContent =
                "Gemini raporu haz\u0131rl\u0131yor...";

            try {
                const response = await fetch(
                    "/api/reports/ai/generate", {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json"
                        },
                        body: JSON.stringify({
                            request_text: requestText
                        })
                    }
                );

                const report = await response.json();

                if (!response.ok ||
                    !["ok","partial"].includes(report.status)) {
                    throw new Error(
                        report.message || "Rapor olusturulamadi."
                    );
                }

                renderAIReport(report);
                refreshAIHistory();

                $("aiReportMessage").textContent =
                    report.status === "partial"
                        ? report.message || "Kismi rapor olusturuldu."
                        : "AI raporu ba\u015far\u0131yla olu\u015fturuldu.";

                if (report.archive_warning) {
                    $("aiReportMessage").textContent +=
                        " " + report.archive_warning;
                }

            } catch (error) {
                $("aiReportMessage").textContent = error.message;

            } finally {
                lock(false);
            }
        };



        async function loadAIHistory() {
            const result = await api("/api/reports/ai/history");

            $("aiReportHistory").innerHTML =
                (result.reports || []).map(record => `
                    <div class="rp-panel">
                        <strong>${esc(record.title)}</strong>
                        <p>${esc(record.created_at)}</p>
                        <div class="rp-actions">
                            <button data-ai-report="${Number(record.report_id)}">
                                G\u00f6r\u00fcnt\u00fcle
                            </button>
                            <a class="rp-pdf"
                                href="/api/reports/ai/${Number(record.report_id)}/download/pdf">
                                PDF
                            </a>
                            <a class="rp-excel"
                                href="/api/reports/ai/${Number(record.report_id)}/download/xlsx">
                                Excel
                            </a>
                        </div>
                    </div>
                `).join("") ||
                "<p>Hen\u00fcz AI raporu yok.</p>";
        }

        function refreshAIHistory() {
            loadAIHistory().catch(error => {
                $("aiReportHistory").textContent = error.message;
            });
        }

        $("aiReportRefresh").onclick = refreshAIHistory;

        $("aiReportHistory").onclick = async event => {
            const button = event.target.closest("[data-ai-report]");
            if (!button || busy) return;

            lock(true);

            try {
                const result = await api(
                    "/api/reports/ai/" + button.dataset.aiReport
                );

                renderAIReport(result.report);
                $("aiReportResult").scrollIntoView({
                    behavior: "smooth"
                });
            } catch (error) {
                $("aiReportMessage").textContent = error.message;
            } finally {
                lock(false);
            }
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
