
(function () {
    "use strict";

    window.setupIntegrationPage = function (root) {

        const esc = value => String(value ?? "-")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");

        root.innerHTML = `
            <section class="integration-page">

                <header>
                    <h2>Otomasyon Entegrasyonlar\u0131</h2>
                    <p>Harici sistemlerle \u00fcr\u00fcn ve stok verisi al\u0131\u015fveri\u015fi yap\u0131n.</p>
                </header>

                <div class="int-grid">

                    <article class="int-card">
                        <h3>Veri D\u0131\u015fa Aktarma</h3>
                        <p>Mevcut aktif \u00fcr\u00fcnleri ve stok miktarlar\u0131n\u0131 indirin.</p>

                        <div class="int-actions">
                            <button id="intExcel" class="int-primary">Excel (.xlsx)</button>
                            <button id="intCsv">CSV (.csv)</button>
                        </div>
                    </article>

                    <article class="int-card">
                        <h3>Harici Veri \u0130\u00e7e Aktarma</h3>

                        <form id="intImport">
                            <label>Kaynak sistem</label>
                            <input id="intSource" required maxlength="80"
                                placeholder="\u00d6rn. Harici otomasyon">

                            <label>Stok dosyas\u0131</label>
                            <input type="file" id="intFile"
                                accept=".csv,.xlsx" required>

                            <small>CSV / Excel, en fazla 300 \u00fcr\u00fcn ve 1 MB.
                                Barkod ve stok s\u00fctunlar\u0131 zorunludur.</small>

                            <button id="intPreviewBtn"
                                class="int-primary" type="submit">
                                Dosyay\u0131 Do\u011frula ve \u00d6nizle
                            </button>
                        </form>
                    </article>
                </div>

                <div id="intMessage" role="status"></div>

                <article class="int-card" id="intPreviewPanel" hidden>
                    <div class="int-heading">
                        <h3>Stok G\u00fcncelleme \u00d6nizlemesi</h3>
                        <span id="intPreviewStatus"></span>
                    </div>

                    <div class="int-grid int-stats">
                        <div><span>Toplam</span><strong id="intTotal">0</strong></div>
                        <div><span>Ge\u00e7erli</span><strong id="intValid">0</strong></div>
                        <div><span>Hatal\u0131</span><strong id="intInvalid">0</strong></div>
                    </div>

                    <div class="int-table-wrap">
                        <table>
                            <thead><tr>
                                <th>Barkod</th>
                                <th>\u00dcr\u00fcn</th>
                                <th>Mevcut</th>
                                <th>Yeni</th>
                                <th>Fark</th>
                                <th>Durum</th>
                            </tr></thead>
                            <tbody id="intRows"></tbody>
                        </table>
                    </div>

                    <div class="int-actions">
                        <button id="intApply" class="int-primary" disabled>
                            Onayla ve Stoklar\u0131 G\u00fcncelle
                        </button>
                    </div>
                </article>

                <article class="int-card">
                    <div class="int-heading">
                        <h3>Entegrasyon Ge\u00e7mi\u015fi</h3>
                        <button id="intRefresh">Yenile</button>
                    </div>
                    <div class="int-table-wrap">
                        <table>
                            <thead><tr>
                                <th>Kaynak</th>
                                <th>Dosya</th>
                                <th>Kay\u0131t</th>
                                <th>G\u00fcncellenen</th>
                                <th>Durum</th>
                                <th>Tarih</th>
                                <th>\u0130\u015flem</th>
                            </tr></thead>
                            <tbody id="intHistory"></tbody>
                        </table>
                    </div>
                </article>


                <dialog id="intConfirmDialog" class="int-confirm-dialog">

                    <h3>Stok Aktar\u0131m\u0131n\u0131 Onayla</h3>

                    <div class="int-confirm-summary">
                        <strong id="intConfirmCount"></strong>
                        <p>Onaylanan stok miktarlar\u0131 mevcut envantere
                        uygulanacak ve stok hareketleri kaydedilecektir.</p>
                    </div>

                    <div class="int-actions">
                        <button id="intConfirmApply"
                            class="int-primary" type="button">
                            Aktar\u0131m\u0131 Tamamla
                        </button>
                        <button id="intConfirmCancel" type="button">
                            Vazge\u00e7
                        </button>
                    </div>

                </dialog>

            </section>
        `;

        const page = root.querySelector(".integration-page");
        const el = id => page.querySelector("#" + id);

        let selected = null;
        let busy = false;

        const labels = {
            previewed: "Onay bekliyor",
            invalid: "Hatal\u0131 dosya",
            applied: "Tamamland\u0131"
        };

        function message(value, error = false) {
            el("intMessage").textContent = value;
            el("intMessage").className = error
                ? "int-error" : "int-success";
        }

        async function api(url, options) {

            const response = await fetch(url, options);

            const data = await response.json();

            if (!response.ok || !data.success)
                throw new Error(data.message || "\u0130\u015flem tamamlanamad\u0131.");

            return data;
        }

        function showPreview(data) {

            selected = data.run;

            el("intPreviewPanel").hidden = false;

            el("intPreviewStatus").textContent =
                labels[selected.status] || selected.status;

            el("intTotal").textContent = selected.rows_total;
            el("intValid").textContent = selected.rows_valid;
            el("intInvalid").textContent = selected.rows_invalid;

            el("intRows").innerHTML = data.items.map(item => {

                const difference =
                    item.previous_stock != null && item.target_stock != null
                    ? item.target_stock - item.previous_stock
                    : null;

                return `
                    <tr>
                        <td>${esc(item.input_barcode)}</td>
                        <td>${esc(item.product_name)}</td>
                        <td>${esc(item.previous_stock)}</td>
                        <td>${esc(item.target_stock)}</td>
                        <td>${difference === null ? "-" :
                            (difference > 0 ? "+" : "") + difference}</td>
                        <td class="${item.error_message ? "int-error-text" : ""}">
                            ${esc(item.error_message || "Uygun")}
                        </td>
                    </tr>
                `;
            }).join("");

            el("intApply").disabled =
                selected.status !== "previewed";
        }

        async function loadHistory() {

            const data = await api("/api/integrations/history");

            if (!page.isConnected) return;

            el("intHistory").innerHTML = data.runs.length
                ? data.runs.map(run => `
                    <tr>
                        <td>${esc(run.source_name)}</td>
                        <td>${esc(run.file_name)}</td>
                        <td>${esc(run.rows_total)}</td>
                        <td>${esc(run.changed_count)}</td>
                        <td><span class="int-status">${esc(labels[run.status])}</span></td>
                        <td>${esc(new Date(run.created_at).toLocaleString("tr-TR"))}</td>
                        <td>
                            <button data-run="${esc(run.run_id)}">Detay</button>
                        </td>
                    </tr>
                `).join("")
                : '<tr><td colspan="7">Hen\u00fcz entegrasyon kayd\u0131 bulunmuyor.</td></tr>';
        }

        async function download(format) {

            try {

                const result = await fetch(
                    "/api/integrations/export?format=" + format
                );

                if (!result.ok) throw new Error("Dosya indirilemedi.");

                const blob = await result.blob();
                const url = URL.createObjectURL(blob);
                const link = document.createElement("a");

                link.href = url;
                link.download = "eczane_stok." + format;

                link.click();

                setTimeout(() => URL.revokeObjectURL(url), 1000);

                message("Stok dosyas\u0131 haz\u0131rland\u0131.");

            } catch (error) {
                message(error.message, true);
            }
        }

        el("intExcel").onclick = () => download("xlsx");
        el("intCsv").onclick = () => download("csv");

        el("intImport").onsubmit = async event => {

            event.preventDefault();

            if (busy) return;

            const file = el("intFile").files[0];

            if (!file) return;

            busy = true;
            selected = null;

            el("intPreviewBtn").disabled = true;
            el("intApply").disabled = true;
            el("intPreviewPanel").hidden = true;

            try {

                const form = new FormData();

                form.append("file", file);
                form.append("source", el("intSource").value);

                const data = await api("/api/integrations/preview", {
                    method: "POST",
                    body: form
                });

                if (!page.isConnected) return;

                showPreview(data);

                message(
                    data.run.rows_invalid
                    ? "Hatal\u0131 sat\u0131rlar d\u00fczeltilmeden aktar\u0131m yap\u0131lamaz."
                    : "\u00d6nizleme tamamland\u0131. Stoklar hen\u00fcz de\u011fi\u015fmedi.",
                    Boolean(data.run.rows_invalid)
                );

                await loadHistory();

            } catch (error) {
                message(error.message, true);
            } finally {
                busy = false;
                el("intPreviewBtn").disabled = false;
            }
        };

        el("intApply").onclick = () => {

            if (busy || !selected || selected.status !== "previewed")
                return;

            el("intConfirmCount").textContent =
                selected.rows_valid + " ge\u00e7erli \u00fcr\u00fcn kayd\u0131";

            el("intConfirmDialog").showModal();
        };

        el("intConfirmCancel").onclick = () =>
            el("intConfirmDialog").close();

        el("intConfirmApply").onclick = async () => {

            if (busy || !selected || selected.status !== "previewed")
                return;

            el("intConfirmDialog").close();

            busy = true;
            el("intApply").disabled = true;

            try {

                const data = await api(
                    "/api/integrations/" + selected.run_id + "/apply",
                    {method: "POST"}
                );

                showPreview(data);

                message(
                    "Aktar\u0131m tamamland\u0131. G\u00fcncellenen \u00fcr\u00fcn: " +
                    data.run.changed_count
                );

                await loadHistory();

            } catch (error) {
                message(error.message, true);
            } finally {
                busy = false;
                el("intApply").disabled =
                    !selected || selected.status !== "previewed";
            }
        };

        el("intHistory").onclick = async event => {

            const button = event.target.closest("[data-run]");

            if (!button || busy) return;

            try {

                const data = await api(
                    "/api/integrations/" + encodeURIComponent(button.dataset.run)
                );

                showPreview(data);
                el("intPreviewPanel").scrollIntoView({behavior: "smooth"});

            } catch (error) {
                message(error.message, true);
            }
        };

        el("intRefresh").onclick = () =>
            loadHistory().catch(error => message(error.message, true));

        loadHistory().catch(error => message(error.message, true));

    };

})();
