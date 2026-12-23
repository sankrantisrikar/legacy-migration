"""The page in a real browser: the live panel, and the static replay served without its server."""
import functools
import http.server
import threading

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import Error, expect, sync_playwright  # noqa: E402

from scripts.live_console import ROOT, running_console  # noqa: E402

SIZES = [(1366, 768), (390, 844)]


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        try:
            found = p.chromium.launch()
        except Error:
            pytest.skip("no browser installed: run playwright install chromium")
        yield found
        found.close()


@pytest.fixture(scope="module")
def live():
    with running_console() as link:
        yield link


@pytest.fixture(scope="module")
def replay():
    if not (ROOT / "docs" / "demo" / "replay.json").exists():
        pytest.skip("no recording yet: run make record")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=ROOT / "docs"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/demo/"
    server.shutdown()


def wait_until_ready(page):
    """The page ignores clicks while it is working, and its button says so."""
    expect(page.locator("#guide-next")).to_have_attribute("aria-busy", "false")


def open_page(browser, link, size):
    page = browser.new_page(viewport={"width": size[0], "height": size[1]})
    page.problems = []
    page.on("pageerror", lambda error: page.problems.append(str(error)))
    page.goto(link)
    expect(page.locator("#guide-count")).to_contain_text("Step 1 of 8")
    wait_until_ready(page)
    return page


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("mode", ["live", "replay"])
def test_guided_demo_from_start_to_finish(browser, request, mode, size):
    page = open_page(browser, request.getfixturevalue(mode), size)
    assert page.evaluate("scrollY") == 0
    if mode == "replay":
        expect(page.locator("#replay-notice")).to_be_in_viewport(ratio=1)
    advance = page.locator("#guide-next")
    advance.focus()
    seen = {}
    for step in range(1, 9):
        expect(page.locator("#guide-count")).to_contain_text(f"Step {step} of 8")
        wait_until_ready(page)
        expect(advance).to_be_in_viewport(ratio=1)
        if mode == "replay":
            expect(page.locator("#replay-notice")).to_be_in_viewport()
        assert page.evaluate("document.documentElement.scrollWidth") <= size[0]
        seen[step] = page.locator("body").inner_text()
        page.keyboard.press("Enter")   # focus stays on the button, so the keyboard is enough
    expect(page.locator("#guide-count")).to_have_text("Demo finished")
    assert "597 same, 0 different, 3 rejected by both" in seen[2]
    assert "ORD-00042" in seen[3] and "quantity 0" in seen[3]
    assert "545 same, 52 different" in seen[6] and "Rule PRC-1 explains it" in seen[6]
    assert "Cutover refused by the server" in seen[7] and "Cutover locked" in seen[7]
    assert "Pricing now runs on the new code" in seen[8] and "simulation" in seen[8]
    expect(page.locator("#decision")).to_contain_text("0 wrong or failed answers")
    advance.click()   # start again
    expect(page.locator("#guide-count")).to_contain_text("Step 1 of 8")
    assert page.problems == []
    page.close()


def test_exploring_by_hand(browser, live):
    page = open_page(browser, live, SIZES[0])
    page.locator("#change").select_option("free_ship_on_subtotal")
    expect(page.locator("#code-diff")).to_contain_text("priced.subtotal")
    page.locator("#run").click()
    expect(page.locator("#groups")).to_contain_text("SHP-3")
    expect(page.locator("#order-body")).to_contain_text("Rule SHP-3 explains it")
    page.locator("#next").click()
    expect(page.locator("#position")).to_have_text("2 of 8")
    expect(page.locator("#cutover")).to_be_disabled()
    page.locator("#ask-anyway").click()
    expect(page.locator("#decision")).to_contain_text("refused")
    page.locator("#order-number").fill("1")
    page.locator("#open-order button").click()
    expect(page.locator("#order-heading")).to_contain_text("ORD-00001")
    assert page.problems == []
    page.close()


def test_the_replay_page_is_the_same_page_as_the_live_one(replay):
    for name in ("app.js", "style.css", "tokens.css"):
        assert (ROOT / "docs" / "demo" / name).read_text() == (ROOT / "lma" / "static" / name).read_text(), (
            f"{name} changed after the recording: run make record")


def test_controls_that_do_nothing_in_the_replay_are_disabled(browser, replay):
    page = open_page(browser, replay, SIZES[0])
    for control in ("#run", "#change", "#cutover", "#reviewer", "#approve button", "#order-number"):
        expect(page.locator(control)).to_be_disabled()
    page.close()


def test_a_server_that_goes_away_is_explained(browser, live):
    page = open_page(browser, live, SIZES[0])
    page.route("**/api/**", lambda route: route.abort())
    page.locator("#guide-next").click()
    expect(page.locator("#error")).to_contain_text("make demo")
    page.close()
