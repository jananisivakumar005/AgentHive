// API client. The access token lives only in memory (never localStorage); the
// refresh token is an httpOnly cookie the browser sends to /api/v1/auth/refresh.
export class ApiError extends Error {
    status;
    code;
    body;
    constructor(status, code, message, body) {
        super(message);
        this.status = status;
        this.code = code;
        this.body = body;
    }
}
let accessToken = null;
let refreshing = null;
const listeners = new Set();
export function onAuthChange(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
}
function setToken(token) {
    accessToken = token;
    listeners.forEach((fn) => fn(token !== null));
}
export function getToken() {
    return accessToken;
}
export async function refresh() {
    refreshing ??= (async () => {
        try {
            const r = await fetch("/api/v1/auth/refresh", { method: "POST", credentials: "include" });
            if (!r.ok) {
                setToken(null);
                return false;
            }
            setToken((await r.json()).access_token);
            return true;
        }
        finally {
            setTimeout(() => (refreshing = null), 0);
        }
    })();
    return refreshing;
}
export async function login(email, password) {
    const r = await fetch("/api/v1/auth/login", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
    });
    if (!r.ok)
        throw await toError(r);
    setToken((await r.json()).access_token);
}
export async function logout() {
    await fetch("/api/v1/auth/logout", { method: "POST", credentials: "include" });
    setToken(null);
}
async function toError(r) {
    let body = {};
    try {
        body = await r.json();
    }
    catch {
        /* non-JSON error */
    }
    return new ApiError(r.status, body.code ?? "ERROR", body.detail ?? r.statusText, body);
}
export async function api(path, init = {}, retry = true) {
    const headers = new Headers(init.headers);
    if (accessToken)
        headers.set("Authorization", `Bearer ${accessToken}`);
    if (init.body && !(init.body instanceof FormData))
        headers.set("Content-Type", "application/json");
    const r = await fetch(`/api/v1${path}`, { ...init, headers, credentials: "include" });
    if (r.status === 401 && retry && (await refresh()))
        return api(path, init, false);
    if (!r.ok)
        throw await toError(r);
    if (r.status === 204)
        return undefined;
    const ctype = r.headers.get("content-type") ?? "";
    return (ctype.includes("json") ? r.json() : r.text());
}
export async function download(path, filename) {
    const r = await fetch(`/api/v1${path}`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    });
    if (!r.ok)
        throw await toError(r);
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
}
