
(function () {
    "use strict";

    const KEY = "eczaneRememberedAccounts";
    const byId = id => document.getElementById(id);

    const panel = byId("accountSwitchPanel");
    const list = byId("asAccounts");
    const dialog = byId("asDialog");
    const form = byId("asForm");
    const email = byId("asEmail");
    const password = byId("asPassword");
    const message = byId("asMessage");
    const submit = byId("asSubmit");

    if (!panel || !dialog || !form) return;

    let currentUser = null;
    let busy = false;

    const roles = {
        admin: "Y\u00f6netici",
        pharmacist: "Eczac\u0131",
        staff: "Kalfa / Personel"
    };

    function readAccounts() {
        try {
            const records = JSON.parse(
                localStorage.getItem(KEY) || "[]"
            );

            return Array.isArray(records)
                ? records.filter(a =>
                    a && typeof a.email === "string" &&
                    typeof a.name === "string"
                )
                : [];
        } catch {
            return [];
        }
    }

    function saveAccounts(records) {
        try {
            localStorage.setItem(
                KEY,
                JSON.stringify(records.slice(0, 10))
            );
        } catch {
            // Storage may be disabled.
        }
    }

    function remember(user) {
        if (!user || !user.email) return;

        const account = {
            email: user.email,
            name: [
                user.first_name,
                user.last_name
            ].filter(Boolean).join(" "),
            role: user.role
        };

        const records = readAccounts().filter(
            a => a.email !== account.email
        );

        records.unshift(account);
        saveAccounts(records);
    }

    function openAccount(account) {
        if (busy || !currentUser) return;

        const dropdown = byId("profileDropdown");
        const trigger = byId("profileTrigger");

        dropdown.hidden = true;
        trigger.setAttribute("aria-expanded", "false");

        form.reset();
        message.textContent = "";

        email.value = account ? account.email : "";
        email.readOnly = Boolean(account);

        byId("asTargetName").textContent = account
            ? account.name + " hesab\u0131na ge\u00e7"
            : "Ge\u00e7mek istedi\u011finiz hesab\u0131 girin.";

        dialog.showModal();

        if (account) {
            password.focus();
        } else {
            email.focus();
        }
    }

    function renderAccounts() {
        list.replaceChildren();

        const accounts = readAccounts().filter(
            a => a.email !== currentUser?.email
        );

        if (!accounts.length) {
            const empty = document.createElement("p");
            empty.className = "as-empty";
            empty.textContent =
                "Hen\u00fcz ba\u015fka hesap eklenmedi.";
            list.appendChild(empty);
        }

        for (const account of accounts) {

            const row = document.createElement("div");
            row.className = "as-account-row";

            const button = document.createElement("button");
            button.type = "button";
            button.className = "as-account";

            const avatar = document.createElement("span");
            avatar.className = "as-avatar";
            avatar.textContent = account.name
                .split(/\s+/)
                .slice(0, 2)
                .map(x => x.charAt(0))
                .join("")
                .toLocaleUpperCase("tr-TR");

            const info = document.createElement("span");
            info.className = "as-account-info";

            const name = document.createElement("strong");
            name.textContent = account.name;

            const role = document.createElement("small");
            role.textContent = roles[account.role] || "";

            info.append(name, role);
            button.append(avatar, info);

            button.addEventListener("click", () => {
                openAccount(account);
            });

            const remove = document.createElement("button");
            remove.type = "button";
            remove.className = "as-remove";
            remove.textContent = "\u00d7";
            remove.title = "Listeden kald\u0131r";
            remove.setAttribute(
                "aria-label",
                account.name + " - listeden kald\u0131r"
            );

            remove.addEventListener("click", () => {
                saveAccounts(
                    readAccounts().filter(
                        a => a.email !== account.email
                    )
                );
                renderAccounts();
            });

            row.append(button, remove);
            list.appendChild(row);
        }
    }

    function closeDialog() {
        if (busy) return;

        password.value = "";
        message.textContent = "";
        dialog.close();
        byId("profileTrigger").focus();
    }

    byId("asAddAccount").addEventListener(
        "click",
        () => openAccount(null)
    );

    byId("asClose").addEventListener(
        "click", closeDialog
    );

    byId("asCancel").addEventListener(
        "click", closeDialog
    );

    dialog.addEventListener("cancel", event => {
        event.preventDefault();
        closeDialog();
    });

    form.addEventListener("submit", async event => {
        event.preventDefault();

        if (busy) return;

        busy = true;
        submit.disabled = true;
        email.disabled = true;
        password.disabled = true;
        byId("asCancel").disabled = true;
        byId("asClose").disabled = true;

        submit.textContent = "Ge\u00e7i\u015f yap\u0131l\u0131yor...";
        message.textContent = "";

        let switched = false;

        try {
            const response = await fetch(
                "/api/auth/login",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify({
                        email: email.value.trim(),
                        password: password.value
                    })
                }
            );

            const result = await response.json();

            if (response.status === 401) {
                message.textContent =
                    "\u015eifre veya e-posta hatal\u0131 " +
                    "ya da hesap pasif durumda.";
                return;
            }

            if (response.status === 403) {
                message.textContent =
                    "Oturum g\u00fcvenlik anahtar\u0131 " +
                    "ge\u00e7ersiz. Sayfay\u0131 yenileyin.";
                return;
            }

            if (!response.ok || !result.success) {
                throw new Error("Account switch failed");
            }

            switched = true;

            remember(result.user);

            window.location.replace("/");

        } catch {
            message.textContent =
                "Hesap de\u011fi\u015ftirilemedi. " +
                "L\u00fctfen tekrar deneyin.";

        } finally {
            password.value = "";

            if (!switched) {
                busy = false;
                submit.disabled = false;
                email.disabled = false;
                password.disabled = false;
                byId("asCancel").disabled = false;
                byId("asClose").disabled = false;

                submit.textContent = "Hesaba Ge\u00e7";
                password.focus();
            }
        }
    });

    Promise.resolve(window.eczaneSession)
        .then(user => {
            if (!user) {
                panel.hidden = true;
                return;
            }

            currentUser = user;
            remember(user);
            renderAccounts();
        })
        .catch(() => {
            panel.hidden = true;
        });

})();
