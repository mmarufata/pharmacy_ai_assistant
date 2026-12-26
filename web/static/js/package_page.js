
(function () {

    "use strict";

    const statuses = {
        in_stock: "Stokta",
        reserved: "Emanet / Ayr\u0131lm\u0131\u015f",
        sold: "Sat\u0131ld\u0131",
        returned_to_supplier: "Depoya \u0130ade",
        quarantined: "Kullan\u0131ma Kapal\u0131"
    };

    const events = {
        register_existing: "Mevcut kutu tan\u0131mland\u0131",
        receive: "Yeni stok giri\u015fi",
        reserve: "Emanet / Ay\u0131rma",
        release: "Ay\u0131rma iptali",
        sell: "Sat\u0131\u015f",
        sale_refund: "Sat\u0131\u015f iadesi",
        return_to_supplier: "Depoya iade",
        quarantine: "Kullan\u0131ma kapatma",
        restore: "Yeniden aktifle\u015ftirme"
    };

    function esc(value) {
        return String(value ?? "").replace(
            /[&<>"']/g,
            c => ({
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#39;"
            })[c]
        );
    }

    function dateOnly(value) {
        if (!value) return "-";
        const parts = String(value).slice(0, 10).split("-");
        return parts.length === 3 ? parts.reverse().join(".") : value;
    }


    function formatTimestamp(value) {

        if (!value) return "-";

        const date = new Date(value);

        if (Number.isNaN(date.getTime())) return "-";

        return new Intl.DateTimeFormat("tr-TR", {
            dateStyle: "medium",
            timeStyle: "short"
        }).format(date);
    }

    function localizeError(value) {

        const messages = {
            "Package already registered.":
                "Bu karekod daha \u00f6nce kaydedilmi\u015f.",
            "No matching product.":
                "Karekod ile e\u015fle\u015fen \u00fcr\u00fcn bulunamad\u0131.",
            "No untracked stock available.":
                "Tan\u0131mlanabilecek kay\u0131ts\u0131z stok kalmad\u0131.",
            "Invalid GTIN check digit.":
                "Ge\u00e7ersiz GTIN numaras\u0131.",
            "Required GS1 fields are missing.":
                "Karekod bilgileri eksik.",
            "Duplicate GS1 field.":
                "Karekodda tekrar eden alan bulundu.",
            "Invalid barcode input.":
                "L\u00fctfen ge\u00e7erli bir barkod veya karekod okutun.",
            "Expired package cannot be registered as available.":
                "Son kullanma tarihi ge\u00e7mi\u015f kutu kaydedilemez.",
            "Expired package cannot be received as available.":
                "Son kullanma tarihi ge\u00e7mi\u015f kutu sto\u011fa al\u0131namaz.",
            "Failed to fetch":
                "Sunucuyla ba\u011flant\u0131 kurulamad\u0131."
        };

        return messages[value] || value;
    }

    async function api(url, method = "GET", data) {
        const options = {method, cache: "no-store"};

        if (data !== undefined) {
            options.headers = {"Content-Type": "application/json"};
            options.body = JSON.stringify(data);
        }

        const response = await fetch(url, options);
        const result = await response.json();

        if (!response.ok || result.success === false) {
            throw new Error(localizeError(result.message || "Islem tamamlanamadi."));
        }

        return result;
    }

    window.setupPackagePage = function (root) {

        root.innerHTML = `
            <section class="package-page">

                <div class="pkg-intro">
                    <h2>Kutu Bazl\u0131 Stok Y\u00f6netimi</h2>
                    <p>GS1 karekod ile ila\u00e7 kutular\u0131n\u0131
                    tan\u0131mlay\u0131n ve stok hareketlerini takip edin.</p>
                </div>

                <div class="pkg-workspace">

                    <article class="pkg-card">
                        <h3>Barkod ve Karekod Okuyucu</h3>

                        <form id="pkgScanForm">
                            <label for="pkgBarcode">
                                Barkod / GS1 DataMatrix
                            </label>

                            <input id="pkgBarcode"
                                type="text"
                                autocomplete="off"
                                spellcheck="false"
                                maxlength="512"
                                placeholder="Karekod okutunuz..."
                                required>

                            <div class="pkg-actions">
                                <button id="pkgScanButton"
                                    class="pkg-primary"
                                    type="submit">Sorgula</button>

                                <button id="pkgClearButton"
                                    class="pkg-secondary"
                                    type="button">Temizle</button>
                            </div>
                        </form>

                        <p class="pkg-help">
                            USB okuyucu veya manuel kod giri\u015fi
                            kullanabilirsiniz.
                        </p>

                        <div id="pkgMessage"
                            class="pkg-message"
                            role="status"
                            aria-live="polite"></div>
                    </article>

                    <article class="pkg-card">
                        <h3>Okutulan Kutu Bilgileri</h3>

                        <div id="pkgScanResult" class="pkg-result">
                            Hen\u00fcz bir karekod okutulmad\u0131.
                        </div>

                        <div class="pkg-actions">
                            <button id="pkgRegister"
                                type="button"
                                class="pkg-secondary" disabled>
                                Mevcut Kutu (Stok De\u011fi\u015fmez)
                            </button>

                            <button id="pkgReceive"
                                type="button"
                                class="pkg-primary" disabled>
                                Yeni Kutu (+1 Stok)
                            </button>
                        </div>
                    </article>

                </div>

                <article class="pkg-card">

                    <div class="pkg-table-heading">
                        <h3>Kay\u0131tl\u0131 \u0130la\u00e7 Kutular\u0131</h3>

                        <div class="pkg-actions">
                            <select id="pkgStatusFilter"
                                aria-label="Kutu durumu">
                                <option value="">T\u00fcm durumlar</option>
                                ${Object.entries(statuses).map(
                                    ([key, value]) =>
                                    `<option value="${key}">${value}</option>`
                                ).join("")}
                            </select>

                            <button id="pkgRefresh"
                                type="button"
                                class="pkg-secondary">Yenile</button>
                        </div>
                    </div>

                    <div class="pkg-table-wrap">
                        <table class="pkg-table">
                            <thead>
                                <tr>
                                    <th>\u00dcr\u00fcn</th>
                                    <th>GTIN</th>
                                    <th>Seri No</th>
                                    <th>Parti No</th>
                                    <th>SKT</th>
                                    <th>Durum</th>
                                    <th>\u0130\u015flem</th>
                                </tr>
                            </thead>
                            <tbody id="pkgRows"></tbody>
                        </table>
                    </div>

                    <div class="pkg-pagination">
                        <span id="pkgPageInfo"></span>
                        <div class="pkg-actions">
                            <button id="pkgPrevious"
                                class="pkg-secondary"
                                type="button">Geri</button>
                            <button id="pkgNext"
                                class="pkg-secondary"
                                type="button">Sonraki</button>
                        </div>
                    </div>

                    <div id="pkgListError" class="pkg-error"
                        role="status"></div>

                </article>


                <article class="pkg-card">
                    <h3>Depoya \u0130ade Ge\u00e7mi\u015fi</h3>
                    <div class="pkg-table-wrap">
                        <table class="pkg-table">
                            <thead>
                                <tr>
                                    <th>\u00dcr\u00fcn</th>
                                    <th>Seri No</th>
                                    <th>Ecza Deposu</th>
                                    <th>\u0130ade Nedeni</th>
                                    <th>Tarih</th>
                                </tr>
                            </thead>
                            <tbody id="pkgReturnRows"></tbody>
                        </table>
                    </div>
                </article>


                <article class="pkg-card">
                    <h3>Emanet \u0130la\u00e7lar</h3>

                    <div class="pkg-table-wrap">
                        <table class="pkg-table">
                            <thead>
                                <tr>
                                    <th>M\u00fc\u015fteri</th>
                                    <th>\u00dcr\u00fcn</th>
                                    <th>Seri No</th>
                                    <th>Teslim Tarihi</th>
                                    <th>Not</th>
                                    <th>Durum</th>
                                    <th>\u0130\u015flem</th>
                                </tr>
                            </thead>
                            <tbody id="pkgReservationRows"></tbody>
                        </table>
                    </div>
                </article>

                <dialog id="pkgDetailDialog" class="pkg-dialog">
                    <div class="pkg-table-heading">
                        <h3>Kutu Detaylar\u0131</h3>
                        <button id="pkgCloseDetail"
                            type="button"
                            class="pkg-secondary">Kapat</button>
                    </div>
                    <div id="pkgDetailBody"></div>

                </dialog>

                <dialog id="pkgSaleDialog" class="pkg-dialog">
                    <div class="pkg-table-heading">
                        <h3 id="pkgSaleHeading">Kutu Sat\u0131\u015f\u0131</h3>
                        <button id="pkgSaleClose" type="button"
                            class="pkg-secondary">Kapat</button>
                    </div>

                    <div id="pkgSaleSummary" class="pkg-sale-summary"></div>

                    <form id="pkgSaleForm" class="pkg-sale-form">

                        <div id="pkgSaleCustomerGroup">
                            <label for="pkgSaleCustomer">M\u00fc\u015fteri</label>
                            <select id="pkgSaleCustomer">
                                <option value="">M\u00fc\u015fteri se\u00e7meden sat\u0131\u015f</option>
                            </select>
                        </div>

                        <div>
                            <label for="pkgSalePayment">\u00d6deme y\u00f6ntemi</label>
                            <select id="pkgSalePayment" required>
                                <option value="">Se\u00e7iniz</option>
                                <option value="cash">Nakit</option>
                                <option value="credit_card">Kredi Kart\u0131</option>
                                <option value="other">Di\u011fer</option>
                            </select>
                        </div>

                        <p class="pkg-help">
                            Onayland\u0131\u011f\u0131nda sat\u0131\u015f kaydedilir
                            ve stok bir adet azalt\u0131l\u0131r.
                        </p>

                        <div id="pkgSaleError" class="pkg-error"
                            role="alert"></div>

                        <div class="pkg-actions">
                            <button id="pkgSaleConfirm" type="submit"
                                class="pkg-primary">
                                Sat\u0131\u015f\u0131 Tamamla
                            </button>
                            <button id="pkgSaleCancel" type="button"
                                class="pkg-secondary">Vazge\u00e7</button>
                        </div>

                    </form>
                </dialog>

            </section>
        `;

        const page = root.querySelector(".package-page");
        const el = id => page.querySelector("#" + id);

        let raw = "";
        let scanned = null;
        let busy = false;
        let offset = 0;
        let listVersion = 0;
        let reservationRecords = [];
        let saleRecord = null;
        let saleBusy = false;

        const limit = 50;

        const scanSaleButton = document.createElement("button");
        scanSaleButton.type = "button";
        scanSaleButton.className = "pkg-primary pkg-scan-sale";
        scanSaleButton.textContent = "Karekodla Sat\u0131\u015f Yap";
        scanSaleButton.hidden = true;

        const resultCard = page.querySelector(".pkg-result")
            ?.closest(".pkg-card");

        if (resultCard) resultCard.appendChild(scanSaleButton);

        function updateSaleButton() {

            const pkg = scanned?.registered_package;

            scanSaleButton.hidden = !(
                scanned?.matched &&
                pkg?.status === "in_stock" &&
                !pkg?.data_mismatch
            );

            scanSaleButton.disabled = busy || saleBusy;
        }

        scanSaleButton.onclick = async () => {

            const pkg = scanned?.registered_package;

            if (!pkg || pkg.status !== "in_stock" || busy || saleBusy)
                return;

            scanSaleButton.disabled = true;

            try {
                const result = await api(
                    "/api/packages/" +
                    encodeURIComponent(pkg.package_id)
                );

                if (!page.isConnected ||
                    scanned?.registered_package?.package_id !== pkg.package_id)
                    return;

                if (result.package.status !== "in_stock")
                    throw new Error("Kutu artik satisa uygun degil.");

                openPackageSale(result.package, false);

            } catch (error) {
                message(localizeError(error.message), true);
            } finally {
                updateSaleButton();
            }
        };

        async function openPackageSale(record, isReservation) {

            if (saleBusy || el("pkgSaleDialog").open) return;

            if (record.product_category === "Re\u00e7eteli \u0130la\u00e7") {
                message(
                    "Re\u00e7eteli ila\u00e7lar re\u00e7ete mod\u00fcl\u00fcnden i\u015flenmelidir.",
                    true
                );
                el("pkgMessage").scrollIntoView({block: "center"});
                return;
            }

            saleRecord = {
                record,
                isReservation
            };

            const selected = saleRecord;
            const price = Number(record.unit_price);

            const formattedPrice = Number.isFinite(price)
                ? new Intl.NumberFormat("tr-TR", {
                    style: "currency",
                    currency: "TRY"
                }).format(price)
                : "-";

            el("pkgSaleHeading").textContent = isReservation
                ? "Emanet \u0130la\u00e7 Teslimi"
                : "Karekodlu Sat\u0131\u015f";

            el("pkgSaleSummary").innerHTML = `
                <strong>${esc(record.product_name)}</strong>
                <div>Seri No: ${esc(record.serial_number)}</div>
                ${isReservation
                    ? `<div>M\u00fc\u015fteri: ${esc(record.customer_name)}</div>`
                    : ""}
                <div>Adet: 1</div>
                <div class="pkg-sale-price">${esc(formattedPrice)}</div>
            `;

            el("pkgSaleCustomerGroup").hidden = isReservation;
            el("pkgSalePayment").value = "";
            el("pkgSaleError").textContent = "";

            el("pkgSaleCustomer").innerHTML =
                '<option value="">Musteri secmeden satis</option>';

            el("pkgSaleConfirm").textContent = isReservation
                ? "Teslim Et ve Sat\u0131\u015f\u0131 Kaydet"
                : "Sat\u0131\u015f\u0131 Tamamla";

            el("pkgSaleDialog").showModal();

            if (!isReservation) {

                try {
                    const result = await api("/api/customers");

                    if (!page.isConnected || saleRecord !== selected)
                        return;

                    const customers = Array.isArray(result)
                        ? result
                        : result.customers || result.data || [];

                    el("pkgSaleCustomer").innerHTML =
                        '<option value="">Musteri secmeden satis</option>' +
                        customers.map(c => {
                            const id = c.customer_id ?? c.id;
                            const name = c.full_name || c.name ||
                                [c.first_name, c.last_name]
                                    .filter(Boolean).join(" ");

                            return `<option value="${esc(id)}">${esc(name)}</option>`;
                        }).join("");

                } catch (error) {
                    el("pkgSaleError").textContent =
                        "M\u00fc\u015fteri listesi y\u00fcklenemedi.";
                }
            }
        }

        function closePackageSale() {
            if (!saleBusy) el("pkgSaleDialog").close();
        }

        el("pkgSaleClose").onclick = closePackageSale;
        el("pkgSaleCancel").onclick = closePackageSale;

        el("pkgSaleDialog").addEventListener("cancel", event => {
            if (saleBusy) event.preventDefault();
        });

        el("pkgSaleDialog").addEventListener("close", () => {
            saleRecord = null;
        });

        el("pkgSaleForm").onsubmit = async event => {

            event.preventDefault();

            if (!saleRecord || saleBusy) return;

            const {record, isReservation} = saleRecord;

            const customerId = isReservation
                ? Number(record.customer_id)
                : Number(el("pkgSaleCustomer").value) || null;

            const paymentMethod = el("pkgSalePayment").value;

            if (!["cash", "credit_card", "other"].includes(paymentMethod))
                return;

            saleBusy = true;

            el("pkgSaleConfirm").disabled = true;
            el("pkgSaleCancel").disabled = true;
            el("pkgSaleClose").disabled = true;
            el("pkgSaleError").textContent = "";

            try {

                const result = await api("/api/sales", "POST", {
                    product_id: Number(record.product_id),
                    quantity: 1,
                    customer_id: customerId,
                    payment_method: paymentMethod,
                    package_ids: [Number(record.package_id)]
                });

                el("pkgSaleDialog").close();

                resetScan();

                message(
                    (isReservation
                        ? "Emanet teslim edildi."
                        : "Kutu sat\u0131\u015f\u0131 tamamland\u0131.") +
                    " Sat\u0131\u015f No: " + result.sale_id +
                    " | Kalan stok: " + result.remaining_stock
                );

                await load();
                await loadReservations();

                el("pkgMessage").scrollIntoView({
                    behavior: "smooth",
                    block: "center"
                });

            } catch (error) {

                el("pkgSaleError").textContent =
                    localizeError(error.message);

            } finally {

                saleBusy = false;

                el("pkgSaleConfirm").disabled = false;
                el("pkgSaleCancel").disabled = false;
                el("pkgSaleClose").disabled = false;

                updateSaleButton();
            }
        };



        function message(value, isError = false) {
            el("pkgMessage").textContent = value;
            el("pkgMessage").classList.toggle(
                "pkg-error", isError
            );
        }

        function controls() {
            updateSaleButton();

            const ready = !busy &&
                scanned?.matched &&
                scanned?.scan_type === "datamatrix" &&
                !scanned?.registered_package;

            el("pkgRegister").disabled = !ready;
            el("pkgReceive").disabled = !ready;
            el("pkgScanButton").disabled = busy;
            el("pkgBarcode").disabled = busy;
            el("pkgClearButton").disabled = busy;
        }

        function resetScan() {
            raw = "";
            scanned = null;
            el("pkgScanResult").textContent =
                "Hen\u00fcz bir karekod okutulmad\u0131.";
            controls();
        }

        el("pkgBarcode").addEventListener("input", function () {
            resetScan();
            message("");
        });

        el("pkgClearButton").onclick = function () {
            el("pkgBarcode").value = "";
            resetScan();
            message("");
            el("pkgBarcode").focus();
        };

        el("pkgScanForm").onsubmit = async function (event) {

            event.preventDefault();

            if (busy) return;

            raw = el("pkgBarcode").value;
            busy = true;
            controls();
            message("Sorgulan\u0131yor...");

            try {

                scanned = await api(
                    "/api/packages/scan", "POST",
                    {barcode: raw}
                );

                if (!page.isConnected) return;

                const p = scanned.product;
                const k = scanned.package;
                const registered = scanned.registered_package;

                el("pkgScanResult").innerHTML = `
                    <div class="pkg-product-name">
                        ${esc(p?.name || "\u00dcr\u00fcn bulunamad\u0131")}
                    </div>

                    ${registered ? `
                        <div class="pkg-scan-status ${registered.data_mismatch ? "pkg-scan-warning" : ""}">
                            <strong>${registered.data_mismatch
                                ? "Karekod bilgileri kay\u0131tla uyu\u015fmuyor"
                                : "\u00d6nceden kay\u0131tl\u0131 kutu"}
                            </strong>
                            <span>Durum: ${esc(statuses[registered.status] || registered.status)}</span>
                        </div>
                    ` : k ? `
                        <div class="pkg-scan-status">
                            Hen\u00fcz kay\u0131tl\u0131 de\u011fil
                        </div>
                    ` : ""}
                    <dl class="pkg-fields">
                        <dt>Barkod</dt><dd>${esc(p?.barcode || "-")}</dd>
                        <dt>Mevcut stok</dt><dd>${esc(p?.stock_quantity ?? "-")}</dd>
                        <dt>GTIN</dt><dd>${esc(k?.gtin || "-")}</dd>
                        <dt>Seri No</dt><dd>${esc(k?.serial_number || "-")}</dd>
                        <dt>Parti No</dt><dd>${esc(k?.lot_number || "-")}</dd>
                        <dt>SKT</dt><dd>${esc(dateOnly(k?.expiry_date))}</dd>
                    </dl>
                `;

                if (registered) {
                    message(
                        registered.data_mismatch
                            ? "Karekod bilgileri kay\u0131tl\u0131 kutuyla uyu\u015fmuyor."
                            : "Bu kutu zaten kay\u0131tl\u0131. Yeni kay\u0131t gerekmiyor.",
                        registered.data_mismatch
                    );
                } else {
                    message(
                        scanned.matched
                            ? "Sorgulama ba\u015far\u0131l\u0131."
                            : "E\u015fle\u015fen \u00fcr\u00fcn bulunamad\u0131.",
                        !scanned.matched
                    );
                }

            } catch (error) {
                scanned = null;
                message(error.message, true);
            } finally {
                busy = false;
                controls();
            }
        };

        async function save(mode) {

            if (busy || !scanned?.matched ||
                scanned.scan_type !== "datamatrix" ||
                scanned.registered_package) return;

            busy = true;
            controls();

            let saved = false;

            try {

                const result = await api(
                    "/api/packages/" + mode,
                    "POST",
                    {barcode: raw}
                );

                saved = true;

                message(
                    mode === "receive"
                        ? `Kutu kaydedildi. Yeni stok: ${result.new_stock}`
                        : "Mevcut kutu tan\u0131mland\u0131. Stok de\u011fi\u015fmedi."
                );

                el("pkgBarcode").value = "";
                resetScan();
                offset = 0;
                await load();

            } catch (error) {
                message(
                    saved ? "Kaydedildi fakat liste yenilenemedi." :
                        error.message,
                    true
                );
            } finally {
                busy = false;
                controls();
                el("pkgBarcode").focus();
            }
        }

        el("pkgRegister").onclick = () => save("register");
        el("pkgReceive").onclick = () => save("receive");

        async function load() {

            const version = ++listVersion;

            el("pkgListError").textContent = "";

            try {

                const status = el("pkgStatusFilter").value;

                const params = new URLSearchParams({
                    limit: String(limit),
                    offset: String(offset)
                });

                if (status) params.set("status", status);

                const data = await api(
                    "/api/packages?" + params.toString()
                );

                if (!page.isConnected ||
                    version !== listVersion) return;

                const rows = data.packages || [];

                el("pkgRows").innerHTML = rows.length
                    ? rows.map(p => `
                        <tr>
                            <td><strong>${esc(p.product_name)}</strong></td>
                            <td>${esc(p.gtin)}</td>
                            <td>${esc(p.serial_number)}</td>
                            <td>${esc(p.lot_number)}</td>
                            <td>${esc(dateOnly(p.expiry_date))}</td>
                            <td><span class="pkg-status">
                                ${esc(statuses[p.status] || p.status)}
                            </span></td>
                            <td>
                                <button type="button"
                                    class="pkg-secondary"
                                    data-package-id="${esc(p.package_id)}">
                                    Detay
                                </button>
                            </td>
                        </tr>
                    `).join("")
                    : `<tr><td colspan="7" class="pkg-empty">
                        Kay\u0131tl\u0131 kutu bulunamad\u0131.
                    </td></tr>`;

                el("pkgPageInfo").textContent =
                    `${rows.length} kay\u0131t g\u00f6steriliyor`;

                el("pkgPrevious").disabled = offset === 0;
                el("pkgNext").disabled = rows.length < limit;

            } catch (error) {
                if (version === listVersion) {
                    el("pkgListError").textContent = error.message;
                }
            }
        }

        el("pkgStatusFilter").onchange = () => {
            offset = 0;
            load();
        };

        el("pkgRefresh").onclick = () => {
            load();
            loadReturns();
            loadReservations();
        };

        el("pkgPrevious").onclick = () => {
            offset = Math.max(0, offset - limit);
            load();
        };

        el("pkgNext").onclick = () => {
            offset += limit;
            load();
        };


        async function loadReturns() {

            try {

                const result = await api("/api/supplier-returns");

                if (!page.isConnected) return;

                const rows = result.returns || [];

                el("pkgReturnRows").innerHTML = rows.length
                    ? rows.map(r => `
                        <tr>
                            <td>${esc(r.product_name)}</td>
                            <td>${esc(r.serial_number)}</td>
                            <td>${esc(r.supplier_name)}</td>
                            <td>${esc(r.reason)}</td>
                            <td>${esc(formatTimestamp(r.returned_at))}</td>
                        </tr>
                    `).join("")
                    : `<tr><td colspan="5" class="pkg-empty">
                        Hen\u00fcz iade kayd\u0131 bulunmuyor.
                    </td></tr>`;

            } catch (error) {
                if (page.isConnected) {
                    el("pkgReturnRows").innerHTML =
                        `<tr><td colspan="5">${esc(error.message)}</td></tr>`;
                }
            }
        }

        async function setupReturnForm(packageRecord) {

            const form = el("pkgReturnForm");

            if (!form) return;

            try {

                const result = await api("/api/suppliers");

                if (!form.isConnected) return;

                const suppliers = Array.isArray(result)
                    ? result
                    : result.suppliers || result.data || [];

                el("pkgReturnSupplier").innerHTML =
                    '<option value="">Depo seciniz</option>' +
                    suppliers.map(s => `
                        <option value="${esc(s.supplier_id ?? s.id)}">
                            ${esc(s.name ?? s.supplier_name)}
                        </option>
                    `).join("");

                if (packageRecord.supplier_id) {
                    el("pkgReturnSupplier").value =
                        String(packageRecord.supplier_id);
                }

                el("pkgReturnSubmit").disabled = false;

            } catch (error) {
                el("pkgReturnError").textContent = error.message;
                return;
            }

            form.onsubmit = async event => {

                event.preventDefault();

                const button = el("pkgReturnSubmit");

                if (button.disabled) return;

                button.disabled = true;

                try {

                    const result = await api(
                        "/api/packages/" + packageRecord.package_id +
                        "/return-to-supplier",
                        "POST",
                        {
                            supplier_id: Number(el("pkgReturnSupplier").value),
                            reason: el("pkgReturnReason").value
                        }
                    );

                    el("pkgDetailDialog").close();

                    message(
                        `Depoya iade tamamlandi. Yeni stok: ${result.new_stock}`
                    );

                    resetScan();
                    await load();
                    await loadReturns();

                } catch (error) {

                    el("pkgReturnError").textContent =
                        localizeError(error.message);

                } finally {
                    button.disabled = false;
                }
            };
        }


        async function loadReservations() {

            try {

                const result = await api("/api/package-reservations");

                if (!page.isConnected) return;

                const labels = {
                    active: "Teslim bekliyor",
                    cancelled: "\u0130ptal edildi",
                    delivered: "Teslim edildi"
                };

                const rows = result.reservations || [];
                reservationRecords = rows;

                el("pkgReservationRows").innerHTML = rows.length
                    ? rows.map(r => `
                        <tr>
                            <td>${esc(r.customer_name)}</td>
                            <td>${esc(r.product_name)}</td>
                            <td>${esc(r.serial_number)}</td>
                            <td>${esc(dateOnly(r.due_date))}</td>
                            <td>${esc(r.note || "-")}</td>
                            <td>${esc(labels[r.status] || r.status)}</td>
                            <td>${r.status === "active" ? `
                                <div class="pkg-row-actions">
                                <button class="pkg-primary"
                                    type="button"
                                    data-deliver-id="${esc(r.reservation_id)}">
                                    Teslim Et
                                </button>
                                <button class="pkg-secondary"
                                    type="button"
                                    data-release-id="${esc(r.reservation_id)}">
                                    Emaneti \u0130ptal Et
                                </button>
                                </div>
                            ` : "-"}</td>
                        </tr>
                    `).join("")
                    : `<tr><td colspan="7" class="pkg-empty">
                        Hen\u00fcz emanet kayd\u0131 bulunmuyor.
                    </td></tr>`;

            } catch (error) {

                if (page.isConnected) {
                    el("pkgReservationRows").innerHTML =
                        `<tr><td colspan="7">${esc(error.message)}</td></tr>`;
                }
            }
        }

        async function setupReservationForm(packageRecord) {

            const form = el("pkgReserveForm");

            if (!form) return;

            try {

                const result = await api("/api/customers");

                if (!form.isConnected) return;

                const customers = Array.isArray(result)
                    ? result
                    : result.customers || result.data || [];

                el("pkgReserveCustomer").innerHTML =
                    '<option value="">Musteri seciniz</option>' +
                    customers.map(c => {

                        const id = c.customer_id ?? c.id;

                        const name = c.full_name || c.name ||
                            [c.first_name, c.last_name]
                                .filter(Boolean).join(" ");

                        return `<option value="${esc(id)}">
                            ${esc(name)}
                        </option>`;
                    }).join("");

                el("pkgReserveSubmit").disabled = false;

            } catch (error) {
                el("pkgReserveError").textContent = error.message;
                return;
            }

            form.onsubmit = async event => {

                event.preventDefault();

                const button = el("pkgReserveSubmit");

                if (button.disabled) return;

                button.disabled = true;

                try {

                    await api(
                        "/api/packages/" + packageRecord.package_id + "/reserve",
                        "POST",
                        {
                            customer_id: Number(el("pkgReserveCustomer").value),
                            due_date: el("pkgReserveDate").value || null,
                            note: el("pkgReserveNote").value
                        }
                    );

                    el("pkgDetailDialog").close();
                    resetScan();

                    message(
                        "Emanet kaydedildi. Fiziksel stok de\u011fi\u015fmedi."
                    );

                    await load();
                    await loadReservations();

                } catch (error) {

                    el("pkgReserveError").textContent =
                        localizeError(error.message);

                } finally {
                    button.disabled = false;
                }
            };
        }

        el("pkgReservationRows").onclick = async event => {

            const deliver = event.target.closest("[data-deliver-id]");

            if (deliver) {
                const record = reservationRecords.find(
                    r => String(r.reservation_id) ===
                         deliver.dataset.deliverId
                );

                if (record) openPackageSale(record, true);
                return;
            }


            const button = event.target.closest("[data-release-id]");

            if (!button || button.disabled) return;

            button.disabled = true;

            try {

                await api(
                    "/api/package-reservations/" +
                    encodeURIComponent(button.dataset.releaseId) +
                    "/release",
                    "POST",
                    {}
                );

                resetScan();
                message("Emanet iptal edildi.");

                await load();
                await loadReservations();

            } catch (error) {
                message(localizeError(error.message), true);
            } finally {
                button.disabled = false;
            }
        };

        el("pkgRows").onclick = async event => {

            const button = event.target.closest("[data-package-id]");

            if (!button) return;

            try {

                const result = await api(
                    "/api/packages/" +
                    encodeURIComponent(button.dataset.packageId)
                );

                if (!page.isConnected) return;

                const p = result.package;


                el("pkgDetailBody").innerHTML = `

                    <div class="pkg-detail-summary">
                        <div>
                            <span class="pkg-detail-label">\u0130la\u00e7 kutusu</span>
                            <h2>${esc(p.product_name)}</h2>
                        </div>

                        <span class="pkg-status">
                            ${esc(statuses[p.status] || p.status)}
                        </span>
                    </div>

                    <div class="pkg-detail-grid">

                        <div>
                            <span>GTIN</span>
                            <strong>${esc(p.gtin)}</strong>
                        </div>

                        <div>
                            <span>Seri numaras\u0131</span>
                            <strong>${esc(p.serial_number)}</strong>
                        </div>

                        <div>
                            <span>Parti numaras\u0131</span>
                            <strong>${esc(p.lot_number)}</strong>
                        </div>

                        <div>
                            <span>Son kullanma tarihi</span>
                            <strong>${esc(dateOnly(p.expiry_date))}</strong>
                        </div>

                    </div>

                    ${p.status === "in_stock" ? `
                        <details class="pkg-reserve-section">
                            <summary>M\u00fc\u015fteriye Emanet Ay\u0131r</summary>

                            <form id="pkgReserveForm">

                                <label for="pkgReserveCustomer">
                                    M\u00fc\u015fteri
                                </label>

                                <select id="pkgReserveCustomer" required>
                                    <option value="">M\u00fc\u015fteri se\u00e7iniz</option>
                                </select>

                                <label for="pkgReserveDate">Teslim tarihi</label>
                                <input id="pkgReserveDate" type="date">

                                <label for="pkgReserveNote">Not</label>
                                <textarea id="pkgReserveNote"
                                    maxlength="255"></textarea>

                                <button id="pkgReserveSubmit"
                                    class="pkg-primary"
                                    type="submit" disabled>
                                    Emaneti Kaydet
                                </button>

                                <p id="pkgReserveError" class="pkg-error"></p>
                            </form>
                        </details>
                    ` : ""}

                    ${p.status === "in_stock" ? `
                        <form id="pkgReturnForm" class="pkg-return-form">
                            <h4>Ecza Deposuna \u0130ade</h4>

                            <label for="pkgReturnSupplier">Ecza deposu</label>
                            <select id="pkgReturnSupplier" required>
                                <option value="">Depo se\u00e7iniz</option>
                            </select>

                            <label for="pkgReturnReason">\u0130ade nedeni</label>
                            <textarea id="pkgReturnReason"
                                maxlength="255" required
                                placeholder="Iade nedenini giriniz..."></textarea>

                            <button id="pkgReturnSubmit"
                                type="submit" class="pkg-danger" disabled>
                                \u0130adeyi Onayla (-1 Stok)
                            </button>

                            <p id="pkgReturnError" class="pkg-error"></p>
                        </form>
                    ` : ""}

                    <h4 class="pkg-history-heading">
                        Hareket ge\u00e7mi\u015fi
                    </h4>

                    <div class="pkg-timeline">
                        ${(result.events || []).map(e => `
                            <div class="pkg-event">
                                <div class="pkg-event-top">
                                    <strong>
                                        ${esc(events[e.event_type] || e.event_type)}
                                    </strong>
                                    <small>${esc(formatTimestamp(e.created_at))}</small>
                                </div>

                                <span>
                                    ${e.from_status
                                        ? esc(statuses[e.from_status] || e.from_status) + " \u2192 "
                                        : ""}
                                    ${esc(statuses[e.to_status] || e.to_status)}
                                </span>

                                ${e.stock_movement_id
                                    ? `<small>Stok hareketi #${esc(e.stock_movement_id)}</small>`
                                    : ""}

                            </div>
                        `).join("")}
                    </div>
                `;

                el("pkgDetailDialog").showModal();
                setupReturnForm(p);
                setupReservationForm(p);

            } catch (error) {
                message(error.message, true);
            }
        };

        el("pkgCloseDetail").onclick = () =>
            el("pkgDetailDialog").close();

        controls();
        el("pkgBarcode").focus();
        load();
        loadReturns();
        loadReservations();
    };

})();
