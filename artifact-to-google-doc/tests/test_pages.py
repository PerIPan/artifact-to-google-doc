"""pages.py on hand-made PDFs: the cases where a picture, not text, decides whether a page is in order."""
from pathlib import Path

from builders import M, PAGE_H, PICTURE, page_and_hints, pdf, run
from gdoc_html import cell

FOOT = PAGE_H - M  # the lowest point of the text area


def check(tmp_path: Path, hints: Path, pages: list, *args: object, links: tuple = ()):
    return run("pages.py", pdf(tmp_path / "doc.pdf", pages, links), hints, *args)


def chart_with_legend(doc) -> None:
    doc.p("Intro text before the chart.")
    doc.pic(PICTURE)
    doc.emit('<p class="legend">Riders per day</p>')
    doc.p("Next paragraph.")


def test_a_picture_parted_from_its_legend_is_a_split_run(tmp_path: Path) -> None:
    hints = page_and_hints(tmp_path, "a", chart_with_legend)
    done = check(tmp_path, hints, [[("text", M + 12, "Intro text before the chart."), ("img", FOOT - 300, FOOT)],
                                   [("text", M + 12, "Riders per day"), ("text", M + 40, "Next paragraph.")]])
    assert done.returncode == 1, done.stdout
    assert "kept on one page: 0 of 1 runs" in done.stdout
    assert "SPLIT pages 1-2" in done.stdout and "next round: --breaks 1" in done.stdout


def test_the_same_run_on_one_page_is_in_order(tmp_path: Path) -> None:
    hints = page_and_hints(tmp_path, "a", chart_with_legend)
    done = check(tmp_path, hints, [[("text", M + 12, "Intro text before the chart."), ("img", 200, 500),
                                    ("text", 520, "Riders per day"), ("text", 560, "Next paragraph.")]])
    assert done.returncode == 0, done.stdout
    assert "kept on one page: 1 of 1 runs" in done.stdout


def heading_then_chart(doc) -> None:
    doc.heading(1, "Part one")
    doc.p("Some text.")
    doc.heading(3, "Chart")
    doc.pic(PICTURE)
    doc.p("After the chart.")


def test_a_heading_with_its_chart_at_the_foot_of_a_page_is_not_stranded(tmp_path: Path) -> None:
    hints = page_and_hints(tmp_path, "b", heading_then_chart)
    done = check(tmp_path, hints, [[("text", M + 14, "Part one"), ("text", M + 40, "Some text."), ("text", 440, "Chart"),
                                    ("img", 450, 750)], [("text", M + 12, "After the chart.")]])
    assert done.returncode == 0, done.stdout
    assert "headings left as the last text on a page: 0" in done.stdout


def test_a_heading_parted_from_its_chart_is_stranded_and_gets_a_break(tmp_path: Path) -> None:
    hints = page_and_hints(tmp_path, "b", heading_then_chart)
    done = check(tmp_path, hints, [[("text", M + 14, "Part one"), ("text", M + 40, "Some text."), ("text", 760, "Chart")],
                                   [("img", M + 4, M + 304), ("text", M + 330, "After the chart.")]])
    assert done.returncode == 1, done.stdout
    assert "next round: --breaks 2" in done.stdout


def test_a_link_to_a_picture_lands_on_the_pictures_page(tmp_path: Path) -> None:
    def build(doc) -> None:
        doc.p('See <a href="#fig1">Figure 1</a> below.')
        doc.pending.append("fig1")
        doc.pic(PICTURE)
        doc.p("After the figure.")

    hints = page_and_hints(tmp_path, "c", build)
    pages = [[("text", M + 12, "See Figure 1 below."), ("img", FOOT - 300, FOOT)], [("text", M + 12, "After the figure.")]]
    right = check(tmp_path, hints, pages, links=[(0, (M + 20, M, M + 70, M + 16), 0)])
    assert right.returncode == 0, right.stdout
    assert "1 land on their bookmark's page, 0 on another page" in right.stdout
    wrong = check(tmp_path, hints, pages, links=[(0, (M + 20, M, M + 70, M + 16), 1)])
    assert wrong.returncode == 1
    assert "link to fig1 on page 1 lands on page 2, its bookmark is on page [1]" in wrong.stdout


def long_table(doc) -> None:
    doc.p("Intro.")
    doc.heading(3, "Log")
    doc.table([f"<tr>{cell(f'Row {n}')}</tr>" for n in range(1, 81)])
    doc.p("After the log.")


def rows(first: int, last: int, y: float) -> list[tuple]:
    return [("text", y + 14 * (n - first), f"Row {n}") for n in range(first, last + 1)]


def test_a_table_longer_than_a_page_is_left_where_it_starts(tmp_path: Path) -> None:
    hints = page_and_hints(tmp_path, "d", long_table)
    done = check(tmp_path, hints, [[("text", M + 12, "Intro."), ("text", 200, "Log"), *rows(1, 39, 220)],
                                   [*rows(40, 80, M + 12), ("text", 700, "After the log.")]])
    assert done.returncode == 0, done.stdout
    assert "longer than a page (pages 1-2" in done.stdout and "next round" not in done.stdout


def test_a_long_table_that_starts_at_the_foot_of_a_page_gets_a_break(tmp_path: Path) -> None:
    hints = page_and_hints(tmp_path, "d", long_table)
    done = check(tmp_path, hints, [[("text", M + 12, "Intro."), ("text", 730, "Log"), *rows(1, 2, 746)],
                                   [*rows(3, 50, M + 12)], [*rows(51, 80, M + 12), ("text", 600, "After the log.")]])
    assert done.returncode == 1, done.stdout
    assert "SPLIT pages 1-3" in done.stdout and "next round: --breaks 1" in done.stdout


def test_a_break_that_was_not_needed_is_taken_back(tmp_path: Path) -> None:
    hints = page_and_hints(tmp_path, "a", chart_with_legend)
    done = check(tmp_path, hints, [[("text", M + 12, "Intro text before the chart.")],
                                   [("img", M + 4, M + 304), ("text", M + 330, "Riders per day"), ("text", M + 360, "Next paragraph.")]],
                 "--breaks", "1")
    assert done.returncode == 1, done.stdout
    assert "page break before block 1 was not needed" in done.stdout
    assert "next round: --breaks \n" in done.stdout


def test_a_page_with_little_on_it_is_named(tmp_path: Path) -> None:
    hints = page_and_hints(tmp_path, "a", chart_with_legend)
    done = check(tmp_path, hints, [[("text", M + 12, "Intro text before the chart.")],
                                   [("img", M + 4, M + 304), ("text", M + 330, "Riders per day"), ("text", M + 360, "Next paragraph.")]])
    assert "pages less than a quarter full (look at them): page 1 (2%)" in done.stdout
