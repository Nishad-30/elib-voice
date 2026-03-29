/* auth.js — JWT helpers used by every page */
const Auth = {
    getAccess()  { return localStorage.getItem("access_token"); },
    getRefresh() { return localStorage.getItem("refresh_token"); },
    getUser()    { return JSON.parse(localStorage.getItem("user") || "null"); },

    save(tokens, user) {
        localStorage.setItem("access_token",  tokens.access);
        localStorage.setItem("refresh_token", tokens.refresh);
        localStorage.setItem("user", JSON.stringify(user));
    },

    clear() {
        ["access_token","refresh_token","user"].forEach(k => localStorage.removeItem(k));
    },

    isLoggedIn() { return !!this.getAccess(); },

    headers(isFormData = false) {
        const h = { "Authorization": `Bearer ${this.getAccess()}` };
        if (!isFormData) h["Content-Type"] = "application/json";
        return h;
    },

    async api(method, url, body = null, isFormData = false) {
        const opts = { method, headers: this.headers(isFormData) };
        if (body) opts.body = isFormData ? body : JSON.stringify(body);
        let res = await fetch(url, opts);
        if (res.status === 401) {
            const ok = await this.refreshToken();
            if (ok) {
                opts.headers = this.headers(isFormData);
                res = await fetch(url, opts);
            } else {
                this.clear();
                window.location.href = "/login/";
                return null;
            }
        }
        return res;
    },

    async refreshToken() {
        const r = this.getRefresh();
        if (!r) return false;
        const res = await fetch("/api/users/token/refresh/", {
            method:  "POST",
            headers: {"Content-Type": "application/json"},
            body:    JSON.stringify({refresh: r})
        });
        if (res.ok) {
            const d = await res.json();
            localStorage.setItem("access_token", d.access);
            return true;
        }
        return false;
    },

    /** Redirect to /login/ if not authenticated. */
    requireAuth() {
        if (!this.isLoggedIn()) {
            window.location.href = "/login/";
            return false;
        }
        return true;
    },

    /**
     * Redirect to /login/ if not authenticated at all.
     * Redirect to /dashboard/ if logged in but not an admin.
     * Admins have is_admin_user=true OR is_superuser=true.
     */
    requireAdmin() {
        if (!this.isLoggedIn()) {
            window.location.href = "/login/";
            return false;
        }
        const u = this.getUser();
        if (!u || (!u.is_admin_user && !u.is_superuser)) {
            window.location.href = "/dashboard/";
            return false;
        }
        return true;
    },

    /** Returns the correct post-login URL for a user. */
    redirectUrl(user) {
        if (!user) return "/login/";
        if (user.is_admin_user || user.is_superuser) return "/admin/";
        if (!user.profile_completed)                  return "/profile-setup/";
        return "/dashboard/";
    }
};
