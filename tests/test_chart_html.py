from stockwatch import chart_html


def test_markdown_tables_lists_and_headings():
    md = "# T report\n\n## Sec\n\n| A | B |\n| --- | --- |\n| 1 | **x** |\n\n- one\n- two <b>\n"
    out = chart_html.markdown_to_html(md)
    assert "<h1>T report</h1>" in out and "<h2>Sec</h2>" in out
    assert "<th>A</th>" in out and "<td><strong>x</strong></td>" in out
    assert "<li>two &lt;b&gt;</li>" in out


def test_page_embeds_chart_after_title_and_survives_missing_png():
    page = chart_html.build_page("PODD", "# PODD\n\ntext", b"\x89PNG")
    assert page.index("data:image/png;base64") > page.index("</h1>")
    assert "viewport" in page
    no_chart = chart_html.build_page("PODD", "# PODD", None)
    assert "data:image" not in no_chart


def test_index_lists_tickers():
    out = chart_html.build_index([("PODD", "PODD_2026-11-27.html", "week of 2026-11-27")], "")
    assert 'href="PODD_2026-11-27.html"' in out
