from qa_agent.checks import check_html, check_status_code
from qa_agent.models import Severity

GOOD = (
    "<html lang='en'><head><title>Hi</title></head><body><h1>Hi</h1>"
    "<img src='/a.png' alt='A'><button aria-label='Go'></button>"
    "<input id='email'></body></html>"
)


def test_good_page_no_findings() -> None:
    assert check_html(GOOD, "http://localhost/") == []


def test_missing_alt_flagged() -> None:
    findings = check_html(GOOD.replace(" alt='A'", ""))
    assert any(f.title == "Image missing alt text" for f in findings)


def test_broken_image_no_src_flagged() -> None:
    findings = check_html(GOOD.replace("src='/a.png' ", ""))
    assert any(f.category == "broken-image" for f in findings)


def test_unlabeled_button_and_input_flagged() -> None:
    html = GOOD.replace(" aria-label='Go'", "").replace(" id='email'", "")
    titles = {f.title for f in check_html(html)}
    assert "Unlabeled button" in titles
    assert "Unlabeled input" in titles


def test_missing_title_lang_h1_flagged() -> None:
    titles = {f.title for f in check_html("<html><body>hi</body></html>")}
    assert {"Missing page title", "Missing html lang", "Missing h1"} <= titles


def test_status_code_severities() -> None:
    assert check_status_code(200, "u") == []
    assert check_status_code(404, "u")[0].severity is Severity.HIGH
    assert check_status_code(500, "u")[0].severity is Severity.CRITICAL
