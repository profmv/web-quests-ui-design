"""Verify slide toolbar reflow, quest reading order, or lock feedback."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from verify_feedback import run_feedback
from verify_flip import QUEST_URL, run_flip

URL = "http://127.0.0.1:8080/slides/"
QUEST_SUITES = {"flip": run_flip, "feedback": run_feedback}
DEFAULT_OUTPUT = {
    "reflow": "e2-w2-reflow.json",
    "flip": "e3-w1-flip.json",
    "feedback": "e3-w2-feedback.json",
}
CONTROLS = {"search": "#btn-search", "index": "#btn-drawer", "help": "#btn-help", "fullscreen": "#btn-fullscreen"}
PANELS = {"search": "#deck-search-modal", "index": "#deck-drawer", "help": "#deck-help-modal"}


def run_case(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append({"type": "pageerror", "message": str(e)}))
    page.on("console", lambda m: errors.append({"type": "console", "message": m.text}) if m.type == "error" else None)
    page.on("requestfailed", lambda r: errors.append({"type": "requestfailed", "url": r.url, "failure": r.failure}))
    page.on("response", lambda r: errors.append({"type": "http", "url": r.url, "status": r.status}) if r.status >= 400 else None)
    response = page.goto(URL, wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    geometry = page.evaluate("""ids => ({viewport: innerWidth, documentWidth: document.documentElement.scrollWidth,
      controls: Object.fromEntries(Object.entries(ids).map(([name, selector]) => {const e = document.querySelector(selector), r = e.getBoundingClientRect(), s = getComputedStyle(e); return [name, {left:r.left, right:r.right, top:r.top, bottom:r.bottom, width:r.width, height:r.height, visible:s.visibility !== 'hidden' && s.display !== 'none', name:e.getAttribute('aria-label')}]}))})""", CONTROLS)
    checks = {
        "http": bool(response and response.status == 200),
        "document_no_overflow": geometry["viewport"] == width and geometry["documentWidth"] <= width,
    }
    for name, box in geometry["controls"].items():
        checks[f"{name}_within_viewport"] = (
            box["visible"] and box["name"] and box["width"] >= 36 and box["height"] >= 32
            and box["left"] >= 0 and box["right"] <= width and box["top"] >= 0 and box["bottom"] <= 900
        )
    actions = {}
    for name, selector in CONTROLS.items():
        actions[name] = {}
        for mode in ("pointer", "keyboard"):
            page.goto(URL, wait_until="domcontentloaded")
            page.evaluate("document.fonts.ready")
            detail = {"activated": False, "effect": False}
            try:
                if mode == "pointer":
                    box = geometry["controls"][name]
                    x, y = (box["left"] + box["right"]) / 2, (box["top"] + box["bottom"]) / 2
                    hit = page.evaluate("([x,y,selector]) => {const e=document.elementFromPoint(x,y); return !!e && !!e.closest(selector)}", [x, y, selector])
                    detail["hit_target"] = hit
                    if hit:
                        page.mouse.click(x, y)
                        detail["activated"] = True
                else:
                    for _ in range(40):
                        page.keyboard.press("Tab")
                        if page.evaluate("s => document.activeElement === document.querySelector(s)", selector):
                            detail["activated"] = True
                            detail["focus_visible"] = page.locator(selector).evaluate(
                                "e => e.matches(':focus-visible') && getComputedStyle(e).boxShadow !== 'none'"
                            )
                            page.keyboard.press("Enter")
                            break
                if detail["activated"] and name == "fullscreen":
                    page.wait_for_function("!!document.fullscreenElement", timeout=1500)
                    detail["effect"] = True
                    page.evaluate("document.exitFullscreen()")
                elif detail["activated"]:
                    detail["effect"] = page.locator(PANELS[name]).get_attribute("aria-hidden") == "false"
                    if name == "search" and detail["effect"]:
                        page.locator("#modal-search-input").fill("design")
                        detail["search_results"] = page.locator("#modal-search-results .search-result-item").count()
                        detail["effect"] = detail["effect"] and detail["search_results"] > 0
                    if name == "index" and detail["effect"]:
                        detail["index_items"] = page.locator("#drawer-slide-list .drawer-slide-item").count()
                        detail["effect"] = detail["effect"] and detail["index_items"] > 0
                    if name == "help" and detail["effect"]:
                        detail["help_rows"] = page.locator("#deck-help-modal tr").count()
                        detail["effect"] = detail["effect"] and detail["help_rows"] > 0
            except Exception as exc:
                detail["error"] = str(exc)
            actions[name][mode] = detail
            checks[f"{name}_{mode}"] = (
                detail["activated"] and detail["effect"]
                and (mode == "pointer" or detail.get("focus_visible", False))
            )
    checks["browser_errors"] = not errors
    page.close()
    return {"width": width, "height": 900, "status": response.status if response else None, "geometry_before_interaction": geometry, "actions": actions, "errors": errors, "checks": checks}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=DEFAULT_OUTPUT, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    output = args.out or Path(__file__).with_name(DEFAULT_OUTPUT[args.suite])
    quest_suite = QUEST_SUITES.get(args.suite)
    if quest_suite and output.exists():
        parser.error("choose a new --out path to preserve existing quest evidence")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            cases = quest_suite(browser) if quest_suite else [
                run_case(browser, width) for width in (320, 882, 1440)
            ]
        finally:
            browser.close()
    failures = [
        {**{key: c[key] for key in ("width", "scenario") if key in c}, "check": k}
        for c in cases for k, v in c["checks"].items() if not v
    ]
    report = {
        "suite": args.suite, "url": QUEST_URL if quest_suite else URL,
        "cases": cases, "failures": failures, "passed": bool(cases) and not failures,
    }
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "failures": failures, "output": str(output)}, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
