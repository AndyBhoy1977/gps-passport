"""One-page-plus player profile as a PDF, for welcoming a player into camp or a loan check-in."""
from __future__ import annotations

import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4, landscape  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether  # noqa: E402

GOLD = colors.HexColor("#A8862F")
INK = colors.HexColor("#1A1A1A")
MUTED = colors.HexColor("#666666")
S = {
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=INK),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12.5, leading=16, textColor=INK, spaceBefore=6, spaceAfter=3),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=10.5, textColor=MUTED),
    "kick": ParagraphStyle("kick", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=GOLD),
}


def _table(df: pd.DataFrame, widths=None, font=8) -> Table:
    data = [list(df.columns)] + df.astype(str).values.tolist()
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", font), ("FONT", (0, 1), (-1, -1), "Helvetica", font),
        ("TEXTCOLOR", (0, 0), (-1, 0), MUTED), ("LINEBELOW", (0, 0), (-1, 0), 0.8, GOLD),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#E2E2E2")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    return t


def _chart(pm: pd.DataFrame, ref: pd.Timestamp, colours: dict, width_mm: float) -> Image:
    tl = pm[pm["date"] > ref - pd.Timedelta(days=42)]
    fig, axes = plt.subplots(1, 2, figsize=(11, 2.9), dpi=170)
    for ax, (col, lab) in zip(axes, [("distance_m", "Distance (m)"), ("hsr_m", "HSR (m)")]):
        d = tl.groupby(["date", "source"])[col].sum().unstack(fill_value=0)
        bottom = None
        for src in d.columns:
            ax.bar(d.index, d[src], bottom=bottom, width=0.75, color=colours.get(src, "#C9A24A"), label=src)
            bottom = d[src] if bottom is None else bottom + d[src]
        ax.set_title(lab, loc="left", fontsize=10, fontweight="bold", color="#1A1A1A")
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=7.5, colors="#555555")
        ax.grid(axis="y", color="#E6E6E6", lw=0.6)
        ax.set_axisbelow(True)
        ax.xaxis.set_major_locator(matplotlib.dates.WeekdayLocator(byweekday=0))
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b"))
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, fontsize=8, frameon=False, loc="upper center", ncol=len(l), bbox_to_anchor=(0.5, 1.07))
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    w = width_mm * mm
    return Image(buf, width=w, height=w * 2.9 / 11)


def player_pdf(player: str, pm: pd.DataFrame, prep: pd.DataFrame, th, ref: pd.Timestamp, colours: dict,
               photo: bytes | None = None, details: dict | None = None) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"{player} GPS passport")
    W = landscape(A4)[0] - 28 * mm
    pm = pm[pm["date"] <= ref]
    l28 = pm[pm["date"] > ref - pd.Timedelta(days=28)]
    l7 = pm[pm["date"] > ref - pd.Timedelta(days=7)]
    basis = pm["threshold_basis"].iloc[-1]
    thr = (f"HSR from {pm['hsr_threshold'].iloc[-1] * 3.6:.1f} km/h, sprint from {pm['sprint_threshold'].iloc[-1] * 3.6:.1f} km/h"
           + (f" ({th.hsr_pct:g}% and {th.sprint_pct:g}% of max speed {basis})" if basis else "")
           + f", accelerations from {th.accel:g} m/s² and decelerations from -{th.decel:g} m/s², lasting at least {th.min_accel_s:g} s"
           + (f" (speed zones: {', '.join(f'{z * 3.6:g}' for z in th.zones)} km/h)." if th.zones else "."))
    details = details or {}
    sub = " · ".join(x for x in [f"#{details['number']}" if details.get("number") else "", details.get("position") or ""] if x)
    name_block = [Paragraph(player, S["h1"])] + ([Paragraph(sub, S["body"])] if sub else [])
    head = Table([[Image(io.BytesIO(photo), width=20 * mm, height=20 * mm) if photo else "", name_block]],
                 colWidths=[24 * mm, None], style=[("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])
    el = [Paragraph("GPS PASSPORT · ONE SET OF THRESHOLDS FOR EVERY SOURCE", S["kick"]), Spacer(1, 4),
          head, Spacer(1, 3),
          Paragraph(f"Sessions up to {ref:%d %B %Y}. Sources: {', '.join(pm['source'].unique())}. "
                    f"GPS systems: {', '.join(pm['system'].unique())}.", S["body"]),
          Paragraph("Every session was recalculated from the raw export with: " + thr, S["small"]), Spacer(1, 6)]
    rows = []
    for lab, f in [("Sessions", None), ("Distance (m)", "distance_m"), ("HSR (m)", "hsr_m"), ("Sprint (m)", "sprint_m"),
                   ("Accelerations", "accels"), ("Decelerations", "decels")]:
        a = len(l7) if f is None else l7[f].sum()
        b = len(l28) / 4 if f is None else l28[f].sum() / 4
        rows.append([lab, f"{a:,.0f}", f"{b:,.0f}", f"{(a / b - 1) * 100:+.0f}%" if b else "–"])
    kpi = _table(pd.DataFrame(rows, columns=["", "Last 7 days", "4-week weekly average", "Difference"]), [45 * mm, 32 * mm, 42 * mm, 28 * mm], 9)
    best = pm.agg({"max_speed": "max", "peak_1min_m_per_min": "max", "peak_3min_m_per_min": "max", "peak_5min_m_per_min": "max"})
    peaks = _table(pd.DataFrame([["Top speed (m/s)", f"{best['max_speed']:.2f}"], ["Best 1-min (m/min)", f"{best['peak_1min_m_per_min']:.0f}"],
                                 ["Best 3-min (m/min)", f"{best['peak_3min_m_per_min']:.0f}"], ["Best 5-min (m/min)", f"{best['peak_5min_m_per_min']:.0f}"]],
                                columns=["Best in the uploaded data", ""]), [50 * mm, 22 * mm], 9)
    el.append(Table([[kpi, peaks]], colWidths=[W * 0.62, W * 0.38], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    t = (details or {}).get("testing") or {}
    if t.get("max_speed_kmh") or t.get("max_hr"):
        rows = []
        if t.get("max_speed_kmh"):
            top = l28["max_speed"].max() * 3.6
            rows += [["Tested max speed", f"{t['max_speed_kmh']:g} km/h"],
                     ["Top speed, last 28 days", f"{top:.1f} km/h ({100 * top / t['max_speed_kmh']:.0f}% of tested)"],
                     [f"Efforts at or above {th.near_max_pct:g}% of tested max, 28 days", f"{int(l28['near_max_efforts'].sum())}"]]
        if t.get("max_hr"):
            col = f"min_above_{th.hr_pcts[0]:g}pct_hrmax"
            has = l28["hr_peak"].notna().any()
            rows += [["Tested max heart rate", f"{t['max_hr']:g} bpm"],
                     ["Peak heart rate, last 28 days", (f"{l28['hr_peak'].max():.0f} bpm" + (" (heart rate only in: " + ", ".join(l28.dropna(subset=["hr_peak"])["source"].unique()) + ")"
                       if l28["hr_peak"].isna().any() else "")) if has else "No heart rate in these exports"],
                     [f"Minutes at or above {th.hr_pcts[0]:g}% HRmax, 28 days", f"{l28[col].sum():.0f}" if has else "–"]]
        when = f"tested {pd.Timestamp(t['date']):%d %b %Y}" if t.get("date") else "test date not entered"
        el += [Spacer(1, 6), KeepTogether([Paragraph(f"Against testing data ({when})", S["h2"]),
                                           _table(pd.DataFrame(rows, columns=["", ""]), [85 * mm, 85 * mm], 9)])]
    el += [Spacer(1, 6), Paragraph("Last six weeks, coloured by source", S["h2"]), _chart(pm, ref, colours, W / mm)]
    agg = pm.groupby(["type", "source"]).agg(n=("session", "count"), minutes=("minutes", "mean"), dist=("distance_m", "mean"),
                                             hsr=("hsr_m", "mean"), spr=("sprint_m", "mean"), acc=("accels", "mean"),
                                             dec=("decels", "mean"), top=("max_speed", "max")).reset_index()
    agg = agg.assign(minutes=agg.minutes.round(0).astype(int), dist=agg.dist.round(0).astype(int), hsr=agg.hsr.round(0).astype(int),
                     spr=agg.spr.round(0).astype(int), acc=agg.acc.round(0).astype(int), dec=agg.dec.round(0).astype(int), top=agg.top.round(2))
    agg.columns = ["Session type", "Source", "Sessions", "Minutes", "Distance (m)", "HSR (m)", "Sprint (m)", "Accels", "Decels", "Top speed"]
    el.append(KeepTogether([Paragraph("Average per session, by type and source", S["h2"]), _table(agg, font=8.5)]))
    s = l28.sort_values(["date", "start"])[["date", "start", "type", "source", "system", "minutes", "distance_m", "hsr_m", "sprint_m",
                                            "accels", "decels", "max_speed", "signal_lost_pct"]].copy()
    s["date"] = s["date"].dt.strftime("%a %d %b")
    s.columns = ["Date", "Start", "Type", "Source", "System", "Min", "Distance", "HSR", "Sprint", "Acc", "Dec", "Top (m/s)", "Signal lost %"]
    el += [Paragraph("Every session in the last 28 days", S["h2"]), _table(s, font=7.8), Spacer(1, 6),
           Paragraph("Same thresholds remove the differences between clubs' speed bands, not between devices. GPS systems still "
                     "differ, more so at high speed, so read sprint numbers from different systems with care. Minutes are recorded "
                     "time (half-time included on match days).", S["small"])]
    doc.build(el)
    return buf.getvalue()
