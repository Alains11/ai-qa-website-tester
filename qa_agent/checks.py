"""Deterministic HTML, HTTP, broken-image, and accessibility checks."""

from __future__ import annotations

from html.parser import HTMLParser

from qa_agent.models import Finding, Severity


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.images: list[dict[str, str | None]] = []
        self.buttons: list[dict[str, str | None]] = []
        self.inputs: list[dict[str, str | None]] = []
        self.has_title = False
        self.has_h1 = False
        self.html_lang: str | None = None
        self._in_title = False
        self._title_text = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        if tag == "html":
            self.html_lang = attr.get("lang")
        elif tag == "title":
            self._in_title = True
        elif tag == "h1":
            self.has_h1 = True
        elif tag == "img":
            self.images.append(attr)
        elif tag == "button":
            self.buttons.append(attr)
        elif tag == "input":
            self.inputs.append(attr)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
            self.has_title = bool(self._title_text.strip())

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_text += data


def check_status_code(status: int, url: str) -> list[Finding]:
    if status >= 500:
        severity = Severity.CRITICAL
    elif status >= 400:
        severity = Severity.HIGH
    else:
        return []
    return [
        Finding(
            title=f"HTTP {status} response",
            category="http",
            severity=severity,
            description=f"Page returned HTTP {status}.",
            url=url,
        )
    ]


def check_html(html: str, url: str = "") -> list[Finding]:
    parser = _PageParser()
    parser.feed(html)
    findings: list[Finding] = []
    if not parser.has_title:
        findings.append(
            Finding("Missing page title", "a11y", Severity.MEDIUM, "No <title> text.", url)
        )
    if not parser.html_lang:
        findings.append(
            Finding("Missing html lang", "a11y", Severity.LOW, "No lang attribute.", url)
        )
    if not parser.has_h1:
        findings.append(Finding("Missing h1", "a11y", Severity.LOW, "No <h1> heading.", url))
    for img in parser.images:
        if not img.get("src"):
            findings.append(
                Finding(
                    "Broken image (no src)",
                    "broken-image",
                    Severity.HIGH,
                    "An <img> has no src attribute.",
                    url,
                )
            )
        elif img.get("alt") is None:
            findings.append(
                Finding(
                    "Image missing alt text",
                    "a11y",
                    Severity.MEDIUM,
                    f"Image {img['src']} has no alt attribute.",
                    url,
                )
            )
    for button in parser.buttons:
        if not (button.get("aria-label") or button.get("title")):
            findings.append(
                Finding(
                    "Unlabeled button",
                    "a11y",
                    Severity.MEDIUM,
                    "A <button> has no aria-label or title.",
                    url,
                )
            )
    for field in parser.inputs:
        labelled = field.get("aria-label") or field.get("id") or field.get("name")
        if not labelled:
            findings.append(
                Finding(
                    "Unlabeled input",
                    "a11y",
                    Severity.MEDIUM,
                    "An <input> has no label hooks (aria-label/id/name).",
                    url,
                )
            )
    return findings
