(function () {

    "use strict";

    const nativeFetch = window.fetch.bind(window);

    let csrfPromise = null;
    let loginContext = null;
    let sessionChanged = false;

    const sessionEventKey = "eczaneSessionChanged";

    function announceSessionChange() {
        try {
            localStorage.setItem(
                sessionEventKey,
                String(Date.now()) + Math.random()
            );
        } catch {}
    }

    window.addEventListener("storage", event => {
        if (event.key === sessionEventKey) {
            sessionChanged = true;
            csrfPromise = null;
            window.location.replace("/");
        }
    });

    function getCsrfToken() {

        if (!csrfPromise) {

            csrfPromise = nativeFetch("/api/auth/csrf", {
                credentials: "same-origin",
                cache: "no-store"
            })
            .then(async response => {

                const data = await response.json();

                if (!response.ok || !data.csrf_token) {
                    throw new Error("CSRF token unavailable");
                }

                return data.csrf_token;
            })
            .catch(error => {
                csrfPromise = null;
                throw error;
            });
        }

        return csrfPromise;
    }

    window.fetch = async function (input, options) {

        const req = new Request(input, options);

        const url = new URL(req.url);

        if (
            url.origin !== window.location.origin ||
            !url.pathname.startsWith("/api/")
        ) {
            return nativeFetch(req);
        }

        const method = req.method.toUpperCase();

        const headers = new Headers(req.headers);

        if (sessionChanged) {
            throw new Error("Session changed");
        }

        if (!url.pathname.startsWith("/api/auth/")) {
            const user = await window.eczaneSession;

            if (!user || sessionChanged) {
                throw new Error("Session unavailable");
            }

            if (loginContext) {
                headers.set("X-Login-Context", loginContext);
            }
        }

        if (!["GET", "HEAD", "OPTIONS"].includes(method)) {

            const token = await getCsrfToken();

            headers.set("X-CSRF-Token", token);
        }

        const response = await nativeFetch(
            new Request(req, {
                headers: headers,
                credentials: "same-origin"
            })
        );

        if (
            response.status === 401 &&
            url.pathname !== "/api/auth/login"
        ) {
            window.location.replace("/login");
        }

        if (
            response.ok &&
            ["/api/auth/login", "/api/auth/logout"]
                .includes(url.pathname)
        ) {
            sessionChanged = true;
            announceSessionChange();
        }

        if (response.status === 409 && loginContext) {
            const data = await response.clone().json()
                .catch(() => null);

            if (data?.message === "Session changed.") {
                sessionChanged = true;
                window.location.replace("/");
                throw new Error("Session changed");
            }
        }

        return response;
    };

    window.eczaneLogout = async function () {

        try {

            const response = await fetch("/api/auth/logout", {
                method: "POST"
            });

            if (!response.ok) {
                throw new Error("Logout failed");
            }

            csrfPromise = null;

            window.location.replace("/login");

        } catch (error) {

            alert(
                "\u00c7\u0131k\u0131\u015f yap\u0131lamad\u0131. " +
                "L\u00fctfen tekrar deneyin."
            );
        }
    };

    window.eczaneSession = fetch("/api/auth/me", {
        cache: "no-store"
    })
    .then(async response => {

        const data = await response.json();

        if (!response.ok || !data.success) {
            return null;
        }

        loginContext = data.login_context || null;
        document.documentElement.dataset.financialAccess =
            data.user?.permissions?.sales_financials === true
                ? "allowed"
                : "denied";


        document.documentElement.dataset.aiAccess =
            data.user?.permissions?.use_ai === true
                ? "allowed"
                : "denied";

        function applyDashboardPermissions() {

            const section = document
                .getElementById("dashboardAIButton")
                ?.closest("section");

            if (!section) return;

            section.dataset.aiOnly = "true";

            for (const title of section.querySelectorAll("strong")) {

                if (title.textContent.trim() === "Sat\u0131\u015f Analizi") {

                    const card = title.parentElement?.parentElement;

                    if (card) card.dataset.financialOnly = "true";
                }
            }

            if (!data.user?.permissions?.sales_financials) {

                for (const paragraph of section.querySelectorAll("p")) {

                    if (paragraph.textContent.includes("sat\u0131\u015f")) {

                        paragraph.textContent =
                            "Stok durumunuzu analiz edin ve eczane y\u00f6netimini kolayla\u015ft\u0131r\u0131n.";
                    }
                }
            }
        }

        if (document.readyState === "loading") {
            document.addEventListener(
                "DOMContentLoaded",
                applyDashboardPermissions,
                {once: true}
            );
        } else {
            applyDashboardPermissions();
        }

        return data.user;

    })
    .catch(() => null);

})();
