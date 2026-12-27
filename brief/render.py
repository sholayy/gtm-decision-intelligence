#!/usr/bin/env python3
"""
Render the decision brief as one self-contained HTML page.

Reads findings/finding.json (which already carries the diagnosis, the forecast,
and the decision economics) plus the two charts, and writes findings/brief.html
with the images embedded, so the page opens anywhere with no server and no
dependencies. This is the thing you hand to a VP: the priced decision first, the
evidence and the grading underneath.

Run order:  python -m engine.investigate
            python -m forecast.plot
            python -m decision.plot
            python -m brief.render        (writes findings/brief.html)
"""
from __future__ import annotations

import base64
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIND = ROOT / "findings"

DRIVER_LABEL = {
    "segment_mix_shift": "Segment mix shift",
    "within_segment_deal_value": "Deal value within segment",
    "within_segment_conversion": "Conversion within segment (execution)",
    "data_definition_artifact": "Reporting-definition artifact",
    "booking_recording_gap": "Late booking recording",
}


def _img(name: str) -> str | None:
    p = FIND / name
    if not p.exists():
        return None
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()


def _esc(x) -> str:
    return html.escape(str(x))


def _money(x) -> str:
    x = float(x)
    return f"${x/1e6:.1f}M" if abs(x) >= 1e6 else f"${x:,.0f}"


def render() -> str:
    f = json.loads((FIND / "finding.json").read_text())
    econ = f.get("decision_economics") or {}
    be = econ.get("reallocation_break_even", {})
    fc = f.get("forecast") or {}

    drivers = "".join(
        f"<li><b>{_esc(DRIVER_LABEL.get(d, d))}</b></li>" for d in f.get("contributing", [])
    )
    ruled = "".join(
        f"<li>{_esc(DRIVER_LABEL.get(d, d))}</li>" for d in f.get("ruled_out", [])
    )
    reasons = "".join(f"<li>{_esc(r)}</li>" for r in f.get("confidence", {}).get("reasons", []))
    evidence = "".join(
        f"<tr><td>{_esc(e['metric'])}</td><td><code>{_esc(e['source_model'])}</code></td>"
        f"<td class='mono'>{_esc(e['data_version'])}</td></tr>"
        for e in f.get("evidence", [])
    )
    fc_rows = "".join(
        f"<tr><td>{_esc(r['segment'])}</td><td>{r['pct_matured_at_as_of']}%</td>"
        f"<td>{r['observed_conv_at_as_of_pct']}%</td><td><b>{r['forecast_final_conv_pct']}%</b></td>"
        f"<td>{r['realized_final_conv_pct']}%</td></tr>"
        for r in fc.get("by_segment", [])
    )
    forecast_img = _img("forecast.png")
    decision_img = _img("decision.png")

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GTM Decision Brief</title>
<meta name="claude:search" content="A one-page GTM revenue decision brief that prices a sales mix shift. It gives the dollar cost of the shift, value per lead by segment, a maturation-curve forecast backtested against actual, the evidence behind each number, and the risk that would change the call. A CRO-facing investigation summary.">
<style>
 :root {{ --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --accent:#2563eb; --bg:#f8fafc; --flag:#b91c1c; }}
 * {{ box-sizing:border-box; }}
 body {{ margin:0; background:var(--bg); color:var(--ink);
        font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }}
 .wrap {{ max-width:860px; margin:0 auto; padding:32px 20px 64px; }}
 .top {{ display:flex; justify-content:space-between; align-items:baseline; flex-wrap:wrap; gap:8px;
        border-bottom:2px solid var(--ink); padding-bottom:10px; }}
 h1 {{ font-size:22px; margin:0; }}
 .badge {{ font-size:12px; color:#166534; background:#dcfce7; padding:3px 9px; border-radius:999px; }}
 .q {{ color:var(--muted); font-style:italic; margin:14px 0 4px; }}
 .bottom {{ background:#fff; border:1px solid var(--line); border-left:4px solid var(--accent);
           border-radius:8px; padding:18px 20px; margin:18px 0; font-size:18px; font-weight:600; }}
 h2 {{ font-size:14px; letter-spacing:.04em; text-transform:uppercase; color:var(--muted);
       margin:28px 0 8px; }}
 .card {{ background:#fff; border:1px solid var(--line); border-radius:8px; padding:16px 20px; }}
 .grid {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
 ul {{ margin:6px 0; padding-left:20px; }}
 li {{ margin:3px 0; }}
 table {{ width:100%; border-collapse:collapse; font-size:14px; }}
 th,td {{ text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); }}
 th {{ color:var(--muted); font-weight:600; }}
 code,.mono {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:13px; }}
 img {{ width:100%; border:1px solid var(--line); border-radius:8px; margin-top:8px; }}
 .flag {{ color:var(--flag); }}
 .foot {{ color:var(--muted); font-size:13px; margin-top:28px; border-top:1px solid var(--line); padding-top:12px; }}
 @media (max-width:640px) {{ .grid {{ grid-template-columns:1fr; }} }}
</style></head><body><div class="wrap">

 <div class="top">
   <h1>GTM Decision Brief</h1>
   <span class="badge">graded against sealed truth</span>
 </div>
 <div class="q">{_esc(f.get('scenario_question',''))}</div>

 <div class="bottom">{_esc(f.get('bottom_line') or f.get('headline',''))}</div>

 <h2>The decision</h2>
 <div class="card">
   <p>{_esc(f.get('decision',''))}</p>
   <p><b>Break-even.</b> {_esc(be.get('rule',''))}</p>
 </div>

 <h2>What is happening, and why</h2>
 <div class="card">
   <p>{_esc(f.get('headline',''))}</p>
   <p><b>Primary cause:</b> {_esc(DRIVER_LABEL.get(f.get('primary_driver',''), f.get('primary_driver','')))}. {_esc(f.get('primary_driver_explanation',''))}</p>
   <div class="grid" style="margin-top:10px">
     <div><b>Also contributing</b><ul>{drivers or '<li>None</li>'}</ul></div>
     <div><b>Ruled out</b><ul>{ruled or '<li>None</li>'}</ul></div>
   </div>
 </div>

 <h2>The economics</h2>
 {f'<img src="{decision_img}" alt="value per lead and the priced mix shift">' if decision_img else '<div class="card">Run <code>python -m decision.plot</code> to generate this chart.</div>'}

 <h2>The forward read (no fixed window)</h2>
 <div class="card">
   <table><tr><th>Segment</th><th>Matured at {_esc(fc.get('as_of',''))}</th><th>Observed</th><th>Forecast final</th><th>Actual</th></tr>{fc_rows}</table>
 </div>
 {f'<img src="{forecast_img}" alt="maturation curves and forecast vs actual">' if forecast_img else ''}

 <h2>Evidence</h2>
 <div class="card"><table><tr><th>Metric</th><th>Source model</th><th>Data version</th></tr>{evidence}</table></div>

 <h2>Confidence &amp; the risk that would flip this</h2>
 <div class="card">
   <p><b>Confidence: {_esc(f.get('confidence',{}).get('level',''))}</b></p>
   <ul>{reasons}</ul>
   <p class="flag"><b>Risk:</b> {_esc(econ.get('the_risk_that_flips_it',''))}</p>
 </div>

 <div class="foot">Data version {_esc(f.get('data_version',''))}. Every number above traces to a tested model, and the engine that produced this never saw the sealed answer key it is graded against.</div>

</div></body></html>"""


def main():
    FIND.mkdir(exist_ok=True)
    out = FIND / "brief.html"
    out.write_text(render())
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
