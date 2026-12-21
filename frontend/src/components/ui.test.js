import { describe, expect, it } from "vitest";
import { agentColor, agentLabel, agentOrder, AGENTS } from "../lib/agents";
import { fmtMs, fmtUsd, humanize, statusLabel } from "./ui";
describe("formatting", () => {
    it("shows small costs with enough precision and larger ones in cents", () => {
        expect(fmtUsd(0)).toBe("$0");
        expect(fmtUsd(0.0042)).toBe("$0.0042");
        expect(fmtUsd("1.284")).toBe("$1.28");
        expect(fmtUsd(null)).toBe("–");
    });
    it("formats durations", () => {
        expect(fmtMs(820)).toBe("820 ms");
        expect(fmtMs(2500)).toBe("2.5 s");
        expect(fmtMs(40100)).toBe("40 s");
    });
    it("humanizes identifiers and keeps acronyms", () => {
        expect(humanize("business_analytics")).toBe("Business analytics");
        expect(humanize("pii_redaction_rate")).toBe("PII redaction rate");
        expect(humanize(null)).toBe("–");
    });
    it("uses plain words for statuses that need a person", () => {
        expect(statusLabel("awaiting_approval")).toBe("Waiting for you");
        expect(statusLabel("succeeded")).toBe("Succeeded");
    });
});
describe("agent identities", () => {
    it("has a unique colour per agent and a stable order", () => {
        expect(new Set(AGENTS.map((a) => a.color)).size).toBe(AGENTS.length);
        expect(agentOrder("supervisor")).toBe(0);
        expect(agentOrder("unknown")).toBe(AGENTS.length);
        expect(agentLabel("data_analyst")).toBe("Data analyst");
        expect(agentColor("unknown")).toBe("#7d8983");
    });
});
