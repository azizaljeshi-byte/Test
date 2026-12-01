"""One readable HTML page per chart-reader run (offline, no extra packages).

The page holds the report tables and the chart picture in one file, so it opens
the same way on a PC or a phone (double-click, or send the file / put it in a
drive folder). Pure formatting: it never changes a pattern, score or number.
"""

from __future__ import annotations

import base64
import html
import re

_CSS = """
:root{--bg:#fbfaf7;--fg:#1d2330;--mut:#667;--line:#dcd8cf;--head:#efece4;--acc:#6a3fb5}
@media (prefers-color-scheme:dark){:root{--bg:#14171d;--fg:#e8e6df;--mut:#9aa;--line:#2c313b;--head:#1f242d;--acc:#b79cf0}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;
padding:12px max(16px,env(safe-area-inset-left)) 40px max(16px,env(safe-area-inset-right))}
main{max-width:1100px;margin:0 auto}
h1{font-size:1.3rem;margin:.4em 0;text-wrap:balance}
h2{font-size:1.05rem;margin:1.6em 0 .5em;color:var(--acc);border-bottom:1px solid var(--line);padding-bottom:.2em}
h3{font-size:.95rem;margin:1.1em 0 .3em}
.t{overflow-x:auto;margin:.4em 0}
table{border-collapse:collapse;font-size:.85rem;min-width:100%}
th,td{border:1px solid var(--line);padding:5px 8px;text-align:left;vertical-align:top}
th{background:var(--head);white-space:nowrap}
ul{padding-left:1.2em;margin:.3em 0}
li{margin:.15em 0;overflow-wrap:anywhere}
p{margin:.4em 0;color:var(--mut);overflow-wrap:anywhere}
.chart{border:1px solid var(--line);border-radius:6px;overflow:auto;max-height:80vh;background:#fff}
.chart img{display:block;width:100%;cursor:zoom-in}
.chart.zoom img{width:240%;max-width:none;cursor:zoom-out}
.hint{font-size:.8rem;color:var(--mut)}
a{color:var(--acc)}
"""

_JS = """
document.querySelectorAll('.chart').forEach(function(c){
  c.addEventListener('click',function(){c.classList.toggle('zoom')});
});
"""


def _inline(text: str) -> str:
    text = html.escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def markdown_to_html(md: str) -> str:
    """Convert the report's small Markdown subset (headings, tables, bullets)."""
    out: list[str] = []
    lines = md.splitlines()
    i = 0
    in_list = False

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    while i < len(lines):
        line = lines[i]
        if line.startswith("|"):
            close_list()
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            rows = [r for r in rows if not all(set(c) <= set("-: ") for c in r)]
            if rows:
                head, body = rows[0], rows[1:]
                out.append('<div class="t"><table><thead><tr>')
                out.extend(f"<th>{_inline(c)}</th>" for c in head)
                out.append("</tr></thead><tbody>")
                for r in body:
                    out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
                out.append("</tbody></table></div>")
            continue
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(line[2:])}</li>")
        elif line.startswith("# "):
            close_list()
            out.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.startswith("## "):
            close_list()
            out.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("**") and line.endswith("**") and line.count("**") == 2:
            close_list()
            out.append(f"<h3>{_inline(line)}</h3>")
        elif line.strip():
            close_list()
            out.append(f"<p>{_inline(line)}</p>")
        else:
            close_list()
        i += 1
    close_list()
    return "\n".join(out)


def build_page(ticker: str, report_md: str, png_bytes: bytes | None) -> str:
    """Full page: report with the chart picture after the title and first table."""
    body = markdown_to_html(report_md)
    chart = ""
    if png_bytes:
        data = base64.b64encode(png_bytes).decode("ascii")
        chart = (
            '<h2>Chart</h2><p class="hint">Tap the chart to zoom in and out; '
            "pinch also works.</p>"
            f'<div class="chart"><img alt="{html.escape(ticker)} weekly chart" '
            f'src="data:image/png;base64,{data}"></div>'
        )
    # Chart goes right after the title line (the first heading).
    marker = "</h1>"
    pos = body.find(marker)
    if pos >= 0:
        pos += len(marker)
        body = body[:pos] + chart + body[pos:]
    else:
        body = chart + body
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(ticker)} chart reader</title><style>{_CSS}</style></head>"
        f"<body><main>{body}</main><script>{_JS}</script></body></html>"
    )


def build_index(entries: list[tuple[str, str, str]], forming_md: str) -> str:
    """Run summary: forming table plus a link to each ticker's page."""
    links = "".join(
        f'<li><a href="{html.escape(href)}">{html.escape(t)}</a> {html.escape(note)}</li>'
        for t, href, note in entries
    )
    forming = markdown_to_html(forming_md) if forming_md else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Chart reader run</title><style>{_CSS}</style></head><body><main>"
        f"<h1>Chart reader run</h1><h2>Tickers</h2><ul>{links}</ul>"
        f"<h2>Forming now</h2>{forming}</main></body></html>"
    )
