import { describe, expect, it } from "vitest";
import { parseSSE } from "./sse";
describe("parseSSE", () => {
    it("parses complete frames and keeps the partial remainder", () => {
        const buf = 'id: 1-0\nevent: plan\ndata: {"a":1}\n\n: keep-alive\n\nid: 2-0\nevent: comp';
        const { events, rest } = parseSSE(buf);
        expect(events).toEqual([{ id: "1-0", event: "plan", data: '{"a":1}' }]);
        expect(rest).toBe("id: 2-0\nevent: comp");
    });
    it("joins multi-line data and handles CRLF", () => {
        const { events } = parseSSE("event: x\r\ndata: a\r\ndata: b\r\n\r\n");
        expect(events[0]).toEqual({ id: null, event: "x", data: "a\nb" });
    });
});
