
(function () {
    "use strict";

    const roles = {
        admin: "Y\u00f6netici",
        pharmacist: "Eczac\u0131",
        staff: "Kalfa / Personel"
    };

    const menu = document.getElementById("staffMenu");

    Promise.resolve(window.eczaneSession).then(user => {
        if (menu) {
            menu.hidden = !(user && user.role === "admin");
        }
    });

    async function api(url, method = "GET", data) {
        const options = {method, cache: "no-store"};

        if (data !== undefined) {
            options.headers = {
                "Content-Type": "application/json"
            };
            options.body = JSON.stringify(data);
        }

        const response = await fetch(url, options);
        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(
                result.message || "Islem tamamlanamadi."
            );
        }

        return result;
    }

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


    function confirmStaffStatus(record) {

        return new Promise(resolve => {

            const deactivate = record.is_active;

            const dialog = document.createElement("dialog");

            dialog.className = "staff-confirm-dialog";

            dialog.innerHTML = `
                <div class="staff-confirm-icon ${
                    deactivate ? "danger" : "positive"
                }">
                    ${deactivate ? "!" : "&#10003;"}
                </div>

                <h2>${
                    deactivate
                        ? "Personeli Pasifle\u015ftir"
                        : "Personeli Aktifle\u015ftir"
                }</h2>

                <p class="staff-confirm-description"></p>

                <p class="staff-confirm-note">${
                    deactivate
                        ? "Personel sisteme giri\u015f yapamayacakt\u0131r. Ge\u00e7mi\u015f i\u015flem kay\u0131tlar\u0131 korunacakt\u0131r."
                        : "Personel yeniden sisteme giri\u015f yapabilecektir."
                }</p>

                <div class="staff-confirm-actions">
                    <button type="button" data-answer="no"
                            class="staff-confirm-cancel">
                        Vazge&ccedil;
                    </button>

                    <button type="button" data-answer="yes"
                            class="staff-confirm-accept ${
                                deactivate ? "danger" : "positive"
                            }">
                        ${
                            deactivate
                                ? "Pasifle\u015ftir"
                                : "Aktifle\u015ftir"
                        }
                    </button>
                </div>
            `;

            dialog.querySelector(
                ".staff-confirm-description"
            ).textContent =
                record.first_name + " " + record.last_name +
                (deactivate
                    ? " adl\u0131 personelin hesab\u0131n\u0131 pasifle\u015ftirmek istedi\u011finize emin misiniz?"
                    : " adl\u0131 personelin hesab\u0131n\u0131 aktifle\u015ftirmek istedi\u011finize emin misiniz?");

            const previousFocus = document.activeElement;

            let finished = false;

            function finish(answer) {

                if (finished) return;
                finished = true;

                dialog.close();
                dialog.remove();

                if (previousFocus?.isConnected) {
                    previousFocus.focus();
                }

                resolve(answer);
            }

            dialog.querySelector(
                '[data-answer="no"]'
            ).onclick = () => finish(false);

            dialog.querySelector(
                '[data-answer="yes"]'
            ).onclick = () => finish(true);

            dialog.addEventListener("cancel", event => {
                event.preventDefault();
                finish(false);
            });

            dialog.addEventListener("close", () => {
                finish(false);
            });

            document.body.appendChild(dialog);
            dialog.showModal();

            dialog.querySelector(
                '[data-answer="no"]'
            ).focus();
        });
    }

    window.setupStaffPage = async function (container) {

        container.innerHTML = "";

        const user = await window.eczaneSession;

        if (
            !container.isConnected ||
            container.hidden ||
            container.innerHTML !== ""
        ) return;

        if (!user || user.role !== "admin") {
            container.textContent = "Yetkisiz erisim.";
            return;
        }

        container.innerHTML = `
        <section class="staff-page">
            <div class="staff-heading">
                <div>
                    <h2>Personel Y&ouml;netimi</h2>
                    <p>&Ccedil;al&#305;&#351;an hesaplar&#305; ve i&#351;lem takibi</p>
                </div>
                <button id="staffAdd" class="staff-primary">
                    + Yeni Personel
                </button>
            </div>

            <div class="staff-stats">
                <div>
                    <span>Toplam Personel</span>
                    <strong id="staffTotal">0</strong>
                </div>
                <div>
                    <span>Aktif Hesaplar</span>
                    <strong id="staffActive">0</strong>
                </div>
                <div>
                    <span>Pasif Hesaplar</span>
                    <strong id="staffInactive">0</strong>
                </div>
            </div>

            <div id="staffMessage" role="status"></div>

            <div class="staff-panel">
                <div class="staff-toolbar">
                    <h3>Personel Listesi</h3>
                    <input id="staffSearch"
                           placeholder="Personel ara...">
                    <select id="staffRoleFilter">
                        <option value="">T&uuml;m roller</option>
                        <option value="admin">Y&ouml;netici</option>
                        <option value="pharmacist">Eczac&#305;</option>
                        <option value="staff">Kalfa / Personel</option>
                    </select>
                </div>

                <div class="staff-table-wrap">
                    <table class="staff-table">
                        <thead>
                            <tr>
                                <th>Personel</th>
                                <th>Rol</th>
                                <th>Re&ccedil;ete</th>
                                <th>Sat&#305;&#351;</th>
                                <th>Durum</th>
                                <th>&#304;&#351;lemler</th>
                            </tr>
                        </thead>
                        <tbody id="staffRows"></tbody>
                    </table>
                </div>
            </div>

            <dialog id="staffDialog" class="staff-dialog">
                <form id="staffForm">
                    <h2 id="staffFormTitle">Yeni Personel</h2>

                    <label>Ad
                        <input id="staffFirst" required maxlength="80">
                    </label>

                    <label>Soyad
                        <input id="staffLast" required maxlength="80">
                    </label>

                    <label>E-posta
                        <input id="staffEmail" type="email"
                               required maxlength="255"
                               autocomplete="off">
                    </label>

                    <label>Rol
                        <select id="staffRole">
                            <option value="staff">Kalfa / Personel</option>
                            <option value="pharmacist">Eczac&#305;</option>
                            <option value="admin">Y&ouml;netici</option>
                        </select>
                    </label>

                    <label>&#350;ifre
                        <input id="staffPassword"
                               type="password"
                               minlength="10" maxlength="128"
                               autocomplete="new-password">
                    </label>

                    <small id="staffPasswordHint"></small>
                    <p id="staffFormError" role="alert"></p>

                    <div class="staff-form-actions">
                        <button type="button" id="staffClose"
                                class="staff-secondary">
                            Vazge&ccedil;
                        </button>
                        <button type="submit" id="staffSave"
                                class="staff-primary">
                            Kaydet
                        </button>
                    </div>
                </form>
            </dialog>
        </section>`;

        const root = container.querySelector(".staff-page");
        const el = id => root.querySelector("#" + id);

        let records = [];
        let editing = null;
        let busy = false;

        function message(value, error = false) {
            el("staffMessage").textContent = value;
            el("staffMessage").className =
                error ? "staff-error" : "staff-success";
        }

        function render() {

            el("staffTotal").textContent = records.length;

            el("staffActive").textContent =
                records.filter(r => r.is_active).length;

            el("staffInactive").textContent =
                records.filter(r => !r.is_active).length;

            const search = el("staffSearch").value
                .toLocaleLowerCase("tr-TR");

            const role = el("staffRoleFilter").value;

            const filtered = records.filter(r => {
                const value = (
                    r.first_name + " " +
                    r.last_name + " " + r.email
                ).toLocaleLowerCase("tr-TR");

                return value.includes(search) &&
                    (!role || r.role === role);
            });

            el("staffRows").innerHTML = filtered.map(r => `
                <tr>
                    <td>
                        <strong>${esc(r.first_name)}
                                ${esc(r.last_name)}</strong>
                        <small>${esc(r.email)}</small>
                    </td>
                    <td>${esc(roles[r.role] || r.role)}</td>
                    <td>${esc(r.prescription_count)}</td>
                    <td>${esc(r.sale_count)}</td>
                    <td>
                        <span class="staff-badge ${
                            r.is_active ? "active" : "inactive"
                        }">
                            ${r.is_active ? "Aktif" : "Pasif"}
                        </span>
                    </td>
                    <td>
                        <button class="staff-secondary"
                                data-edit="${Number(r.user_id)}">
                            D&uuml;zenle
                        </button>
                        ${r.user_id !== user.user_id ? `
                        <button class="staff-secondary"
                                data-status="${Number(r.user_id)}">
                            ${r.is_active ? "Pasifle\u015ftir" : "Aktifle\u015ftir"}
                        </button>` : ""}
                    </td>
                </tr>
            `).join("") || `
                <tr><td colspan="6">Personel bulunamadi.</td></tr>
            `;
        }

        async function load() {
            const result = await api("/api/staff");
            records = result.staff;
            render();
        }

        function openForm(record = null) {
            editing = record;

            el("staffForm").reset();
            el("staffFormError").textContent = "";

            el("staffFormTitle").textContent =
                record ? "Personel D\u00fczenle" : "Yeni Personel";

            el("staffFirst").value = record?.first_name || "";
            el("staffLast").value = record?.last_name || "";
            el("staffEmail").value = record?.email || "";
            el("staffRole").value = record?.role || "staff";

            el("staffRole").disabled =
                record?.user_id === user.user_id;

            el("staffPassword").required = !record;

            el("staffPasswordHint").textContent = record
                ? "Sifre degismeyecekse bos birakin."
                : "En az 10 karakter kullanin.";

            el("staffDialog").showModal();
        }

        el("staffAdd").onclick = () => {
            if (!busy) openForm();
        };

        el("staffClose").onclick = () => {
            if (!busy) el("staffDialog").close();
        };

        el("staffDialog").addEventListener("cancel", event => {
            if (busy) event.preventDefault();
        });

        el("staffSearch").oninput = render;
        el("staffRoleFilter").onchange = render;

        el("staffForm").onsubmit = async event => {
            event.preventDefault();

            if (busy) return;

            busy = true;
            el("staffSave").disabled = true;
            el("staffClose").disabled = true;
            el("staffFormError").textContent = "";

            let saved = false;

            try {
                const data = {
                    first_name: el("staffFirst").value,
                    last_name: el("staffLast").value,
                    email: el("staffEmail").value,
                    role: el("staffRole").value,
                    password: el("staffPassword").value
                };

                await api(
                    editing
                        ? "/api/staff/" + editing.user_id
                        : "/api/staff",
                    editing ? "PUT" : "POST",
                    data
                );

                saved = true;

                el("staffPassword").value = "";
                el("staffDialog").close();

                await load();

                message("Personel kaydi basariyla kaydedildi.");

            } catch (error) {

                if (saved) {
                    message(
                        "Kaydedildi fakat liste yenilenemedi.",
                        true
                    );
                } else {
                    el("staffFormError").textContent =
                        error.message;
                }

            } finally {
                busy = false;
                el("staffSave").disabled = false;
                el("staffClose").disabled = false;
            }
        };


        const permissionLabels = {
            sales_financials: [
                "Sat\u0131\u015f ve finansal bilgiler",
                "Ciro, sat\u0131\u015f ge\u00e7mi\u015fi ve finansal rapor eri\u015fimi"
            ],
            create_sales: [
                "Sat\u0131\u015f yapma",
                "Yeni sat\u0131\u015f i\u015flemi olu\u015fturma"
            ],
            refund_sales: [
                "Sat\u0131\u015f iadesi",
                "Tamamlanan sat\u0131\u015flar\u0131 iade etme"
            ],
            edit_products: [
                "\u00dcr\u00fcn ve stok y\u00f6netimi",
                "\u00dcr\u00fcn ekleme ve stok bilgilerini d\u00fczenleme"
            ],
            manage_customers: [
                "M\u00fc\u015fteri y\u00f6netimi",
                "M\u00fc\u015fteri kay\u0131tlar\u0131n\u0131 olu\u015fturma ve d\u00fczenleme"
            ],
            manage_prescriptions: [
                "Re\u00e7ete i\u015flemleri",
                "Rol\u00fc kapsam\u0131nda re\u00e7ete i\u015flemleri yapma"
            ],
            use_ai: [
                "AI Asistan",
                "Yapay zek\u00e2 sorgular\u0131na eri\u015fim"
            ]
        };

        const permissionDialog = document.createElement("dialog");

        permissionDialog.className = "staff-permission-dialog";

        permissionDialog.innerHTML = `
            <header class="permission-header">
                <div>
                    <h2>Personel Yetkileri</h2>
                    <p id="permissionPerson"></p>
                </div>
                <button type="button" id="permissionClose">Kapat</button>
            </header>

            <form id="permissionForm">
                <div id="permissionList"></div>

                <p class="permission-note">
                    Personelin rol\u00fcne tan\u0131ml\u0131 olmayan yetkiler a\u00e7\u0131lamaz.
                    Finansal veriler ayr\u0131 izin kapsam\u0131nda korunur.
                </p>

                <div id="permissionError" role="alert"></div>

                <footer class="permission-footer">
                    <button type="button" id="permissionCancel">Vazge\u00e7</button>
                    <button type="submit" id="permissionSave">Yetkileri Kaydet</button>
                </footer>
            </form>
        `;

        root.appendChild(permissionDialog);

        const permEl = id =>
            permissionDialog.querySelector("#" + id);

        let permissionRecord = null;
        let permissionBusy = false;

        function addPermissionButtons() {

            for (const button of el("staffRows").querySelectorAll("[data-edit]")) {

                const id = Number(button.dataset.edit);
                const record = records.find(r => r.user_id === id);

                if (!record || record.role === "admin") continue;

                const parent = button.parentElement;

                if (parent.querySelector("[data-permission]")) continue;

                const permissions = document.createElement("button");

                permissions.type = "button";
                permissions.className = "staff-permission-trigger";
                permissions.dataset.permission = String(id);
                permissions.textContent = "Yetkiler";

                parent.appendChild(permissions);
            }
        }

        new MutationObserver(addPermissionButtons).observe(
            el("staffRows"),
            {childList: true, subtree: true}
        );

        addPermissionButtons();

        function closePermissions() {
            if (!permissionBusy) permissionDialog.close();
        }

        permEl("permissionClose").onclick = closePermissions;
        permEl("permissionCancel").onclick = closePermissions;

        permissionDialog.addEventListener("cancel", event => {
            if (permissionBusy) event.preventDefault();
        });

        async function openPermissions(record) {

            if (permissionBusy || permissionDialog.open) return;

            permissionBusy = true;

            try {

                const profile = await api(
                    "/api/staff/" + record.user_id + "/permissions"
                );

                if (!root.isConnected) return;

                permissionRecord = record;

                permEl("permissionPerson").textContent =
                    [record.first_name, record.last_name]
                        .filter(Boolean).join(" ") ||
                    record.full_name || record.name ||
                    record.username || "Personel";

                const list = permEl("permissionList");
                list.replaceChildren();

                for (const [key, labels] of Object.entries(permissionLabels)) {

                    const row = document.createElement("label");
                    row.className = "permission-row";

                    const content = document.createElement("div");

                    const title = document.createElement("strong");
                    title.textContent = labels[0];

                    const desc = document.createElement("small");
                    desc.textContent = labels[1];

                    content.append(title, desc);

                    const input = document.createElement("input");
                    input.type = "checkbox";
                    input.className = "permission-switch";
                    input.dataset.permissionKey = key;

                    input.checked = Boolean(profile.permissions[key]);
                    input.disabled = !profile.configurable.includes(key);

                    if (input.disabled) {
                        desc.textContent += " \u00b7 Rol izin vermiyor";
                        row.classList.add("permission-unavailable");
                    }

                    row.append(content, input);
                    list.appendChild(row);
                }

                permEl("permissionError").textContent = "";
                permissionDialog.showModal();

            } catch (error) {
                message(error.message, true);
            } finally {
                permissionBusy = false;
            }
        }

        permEl("permissionForm").onsubmit = async event => {

            event.preventDefault();

            if (!permissionRecord || permissionBusy) return;

            const permissions = {};

            permissionDialog.querySelectorAll(
                "[data-permission-key]:not(:disabled)"
            ).forEach(input => {
                permissions[input.dataset.permissionKey] = input.checked;
            });

            permissionBusy = true;
            permEl("permissionSave").disabled = true;
            permEl("permissionError").textContent = "";

            try {

                await api(
                    "/api/staff/" +
                    permissionRecord.user_id +
                    "/permissions",
                    "PUT",
                    {permissions}
                );

                permissionDialog.close();
                message("Personel yetkileri g\u00fcncellendi.");

            } catch (error) {

                permEl("permissionError").textContent = error.message;

            } finally {
                permissionBusy = false;
                permEl("permissionSave").disabled = false;
            }
        };

        el("staffRows").onclick = async event => {

            const permissionButton =
                event.target.closest("[data-permission]");

            if (permissionButton) {

                const id = Number(
                    permissionButton.dataset.permission
                );

                const record = records.find(r => r.user_id === id);

                if (record && !busy) await openPermissions(record);

                return;
            }


            const button = event.target.closest("button");

            if (!button || busy) return;

            const id = Number(
                button.dataset.edit || button.dataset.status
            );

            const record = records.find(r => r.user_id === id);

            if (!record) return;

            if (button.dataset.edit) {
                openForm(record);
                return;
            }

            busy = true;

            let confirmed;

            try {
                confirmed = await confirmStaffStatus(record);
            } catch (error) {
                busy = false;
                message("Onay penceresi acilamadi.", true);
                return;
            }

            if (!confirmed || !root.isConnected) {
                busy = false;
                return;
            }
            button.disabled = true;

            let saved = false;

            try {
                await api(
                    "/api/staff/" + id + "/status",
                    "PATCH",
                    {is_active: !record.is_active}
                );

                saved = true;

                await load();
                message("Hesap durumu guncellendi.");

            } catch (error) {
                message(
                    saved
                        ? "Durum degisti fakat liste yenilenemedi."
                        : error.message,
                    true
                );
            } finally {
                busy = false;
                button.disabled = false;
            }
        };

        try {
            await load();
        } catch (error) {
            message(error.message, true);
        }
    };

})();
