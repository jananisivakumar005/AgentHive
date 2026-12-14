"""Analytics MCP server: deterministic statistics, anomalies, trends, comparisons, charts.

python -m agenthive.mcp_servers.analytics
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agenthive.config import Settings, get_settings
from agenthive.mcp_servers import stats
from agenthive.mcp_servers.common import Envelope, ToolInputError, build_server, runtime, serve
from agenthive.mcp_servers.datasets import FileResolver

Handle = Annotated[
    str,
    Field(
        min_length=36, max_length=140, description="dataset_handle returned by read_csv/read_excel"
    ),
]
Col = Annotated[str, Field(min_length=1, max_length=120)]
DateStr = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]


def create_server(settings: Settings) -> MCPServer:
    server = build_server("analytics", settings, "Deterministic analytics over datasets.")
    rt = runtime("analytics", settings)
    files = FileResolver(settings)

    @server.tool()
    async def calculate_statistics(
        dataset: Handle,
        columns: Annotated[list[Col], Field(min_length=1, max_length=20)],
        group_by: Col | None = None,
        filters: dict[str, str | int | float | list[str | int | float]] | None = None,
    ) -> Envelope:
        """count/sum/mean/median/std/min/max/quartiles, optionally per group."""

        async def run(c: Any) -> Any:
            df, _, _ = await files.load(dataset, c.user_id)
            return stats.calculate_statistics(df, columns, group_by, filters)

        return await rt.run("calculate_statistics", "analytics.calc", run)

    @server.tool()
    async def detect_anomalies(
        dataset: Handle,
        column: Col,
        method: Literal["iqr", "zscore"] = "iqr",
        threshold: Annotated[float, Field(gt=0, le=10)] = 1.5,
        id_column: Col | None = None,
    ) -> Envelope:
        """Flag outliers with IQR fences or z-scores (method and bounds are reported)."""

        async def run(c: Any) -> Any:
            df, _, _ = await files.load(dataset, c.user_id)
            return stats.detect_anomalies(df, column, method, threshold, id_column)

        return await rt.run("detect_anomalies", "analytics.calc", run)

    @server.tool()
    async def analyse_trends(
        dataset: Handle,
        date_column: Col,
        value_column: Col,
        freq: Literal["D", "W", "M", "Q", "Y"] = "M",
        agg: Literal["sum", "mean"] = "sum",
    ) -> Envelope:
        """Aggregate by period and fit a linear trend (slope + 95% CI, largest drop)."""

        async def run(c: Any) -> Any:
            df, _, _ = await files.load(dataset, c.user_id)
            return stats.analyse_trends(df, date_column, value_column, freq, agg)

        return await rt.run("analyse_trends", "analytics.calc", run)

    @server.tool()
    async def compare_periods(
        dataset: Handle,
        date_column: Col,
        value_column: Col,
        period_a_start: DateStr,
        period_a_end: DateStr,
        period_b_start: DateStr,
        period_b_end: DateStr,
        segment_by: Col | None = None,
    ) -> Envelope:
        """Totals and means for two date windows, absolute and % change, per segment."""

        async def run(c: Any) -> Any:
            df, _, _ = await files.load(dataset, c.user_id)
            return stats.compare_periods(
                df,
                date_column,
                value_column,
                (period_a_start, period_a_end),
                (period_b_start, period_b_end),
                segment_by,
            )

        return await rt.run("compare_periods", "analytics.calc", run)

    @server.tool()
    async def generate_chart(
        dataset: Handle,
        kind: Literal["line", "bar"],
        x: Col,
        y: Col,
        title: Annotated[str, Field(max_length=120)] = "",
        freq: Literal["D", "W", "M", "Q", "Y"] | None = None,
    ) -> Envelope:
        """Render a PNG chart into the artifact store; returns its artifact id."""

        async def run(c: Any) -> Any:
            import matplotlib

            matplotlib.use("Agg")
            import matplotlib.pyplot as plt

            df, _, _ = await files.load(dataset, c.user_id)
            if freq:
                series = stats._series(df, x, y, freq, "sum")
                xs, ys = [p.strftime("%Y-%m-%d") for p in series.index], list(series.values)
            else:
                if x not in df.columns:
                    raise ToolInputError(f"column '{x}' not found")
                sub = df[[x, y]].dropna().head(100)
                xs, ys = sub[x].astype(str).tolist(), stats._num(sub, y).tolist()
            fig, ax = plt.subplots(figsize=(8, 4), dpi=110)
            (ax.plot if kind == "line" else ax.bar)(xs, ys)
            ax.set_title(title or f"{y} by {x}")
            ax.tick_params(axis="x", labelrotation=45, labelsize=7)
            fig.tight_layout()
            out_dir = (settings.artifact_root / "charts" / c.execution_id).resolve()
            out_dir.mkdir(parents=True, exist_ok=True)
            artifact = f"chart_{uuid.uuid4().hex[:10]}.png"
            fig.savefig(out_dir / artifact)
            plt.close(fig)
            return {"artifact_id": artifact, "points": len(xs), "kind": kind}

        return await rt.run("generate_chart", "analytics.chart", run)

    return server


if __name__ == "__main__":
    serve("analytics", create_server, get_settings())
