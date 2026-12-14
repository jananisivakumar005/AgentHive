"""Small async load test for the API layer (not the LLM pipeline).

    uv run python scripts/load_test.py --base http://localhost:8000 \
        --email you@example.com --password '...' --requests 1000 --concurrency 50

Reports throughput and latency percentiles per endpoint. Task submission is
included (it enqueues jobs; stop the worker if you don't want them executed).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time

import httpx


async def run(
    base: str, email: str, password: str, n: int, conc: int, submit: bool
) -> dict[str, dict[str, float]]:
    async with httpx.AsyncClient(base_url=base, timeout=30) as c:
        r = await c.post("/api/v1/auth/login", json={"email": email, "password": password})
        r.raise_for_status()
        token = r.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        endpoints = {
            "GET /health/ready": lambda: c.get("/health/ready"),
            "GET /api/v1/tasks": lambda: c.get("/api/v1/tasks?limit=20", headers=h),
            "GET /api/v1/agents": lambda: c.get("/api/v1/agents", headers=h),
        }
        if submit:
            endpoints["POST /api/v1/tasks"] = lambda: c.post(
                "/api/v1/tasks",
                headers=h,
                json={"objective": "Load test: compare revenue across regions for 2025."},
            )
        results: dict[str, dict[str, float]] = {}
        for name, fn in endpoints.items():
            sem = asyncio.Semaphore(conc)
            lat: list[float] = []
            errors = 0

            async def one(fn=fn, sem=sem, lat=lat) -> None:  # type: ignore[no-untyped-def]
                nonlocal errors
                async with sem:
                    t = time.perf_counter()
                    resp = await fn()
                    lat.append((time.perf_counter() - t) * 1000)
                    if resp.status_code >= 400:
                        errors += 1

            t0 = time.perf_counter()
            await asyncio.gather(*[one() for _ in range(n)])
            wall = time.perf_counter() - t0
            lat.sort()
            results[name] = {
                "requests": n,
                "concurrency": conc,
                "errors": errors,
                "rps": round(n / wall, 1),
                "p50_ms": round(statistics.median(lat), 1),
                "p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 1),
                "p99_ms": round(lat[int(0.99 * (len(lat) - 1))], 1),
            }
        return results


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://localhost:8000")
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    p.add_argument("--requests", type=int, default=500)
    p.add_argument("--concurrency", type=int, default=25)
    p.add_argument("--submit", action="store_true", help="also load-test task submission")
    a = p.parse_args()
    print(
        json.dumps(
            asyncio.run(run(a.base, a.email, a.password, a.requests, a.concurrency, a.submit)),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
