// Server-sent events over fetch() so the Authorization header can be sent
// (the native EventSource API cannot set headers). Supports Last-Event-ID resume.
import { getToken, refresh } from "./api";
/** Parse complete SSE frames from a buffer; returns parsed events and the remainder. */
export function parseSSE(buffer) {
    const events = [];
    const frames = buffer.replace(/\r\n/g, "\n").split("\n\n");
    const rest = frames.pop() ?? "";
    for (const frame of frames) {
        let id = null;
        let event = "message";
        const data = [];
        for (const line of frame.split("\n")) {
            if (line.startsWith(":"))
                continue;
            const idx = line.indexOf(":");
            const field = idx === -1 ? line : line.slice(0, idx);
            const value = idx === -1 ? "" : line.slice(idx + 1).replace(/^ /, "");
            if (field === "id")
                id = value;
            else if (field === "event")
                event = value;
            else if (field === "data")
                data.push(value);
        }
        if (data.length || event !== "message")
            events.push({ id, event, data: data.join("\n") });
    }
    return { events, rest };
}
export async function streamEvents(path, onEvent, signal) {
    let lastId = null;
    let attempt = 0;
    while (!signal.aborted) {
        try {
            const headers = { Accept: "text/event-stream" };
            const token = getToken();
            if (token)
                headers.Authorization = `Bearer ${token}`;
            if (lastId)
                headers["Last-Event-ID"] = lastId;
            const r = await fetch(`/api/v1${path}`, { headers, signal });
            if (r.status === 401 && (await refresh()))
                continue;
            if (!r.ok || !r.body)
                throw new Error(`stream failed: ${r.status}`);
            attempt = 0;
            const reader = r.body.getReader();
            const decoder = new TextDecoder();
            let buffer = "";
            for (;;) {
                const { value, done } = await reader.read();
                if (done)
                    break;
                buffer += decoder.decode(value, { stream: true });
                const { events, rest } = parseSSE(buffer);
                buffer = rest;
                for (const ev of events) {
                    if (ev.id)
                        lastId = ev.id;
                    onEvent(ev);
                    if (ev.event === "completed")
                        return;
                }
            }
        }
        catch (err) {
            if (signal.aborted)
                return;
            attempt += 1;
            await new Promise((res) => setTimeout(res, Math.min(10_000, 500 * 2 ** attempt)));
        }
    }
}
