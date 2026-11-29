"""KFP UI 포트폴리오 스크린샷 (Playwright, 1440x900 @2x).

실행: bash docs/capture/capture.sh <run_id>
"""
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090/#"
RUN = sys.argv[1]
OUT = "/work/docs/images"


def shot(page, url, name, click=None, wait=2500):
    page.goto(f"{BASE}{url}")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(wait)
    for label in click or []:
        page.get_by_text(label, exact=True).first.click()
        page.wait_for_timeout(2500)
    page.screenshot(path=f"{OUT}/{name}.png")
    print("saved", name)


with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
    shot(page, f"/runs/details/{RUN}", "kfp_01_run_graph")
    shot(page, f"/runs/details/{RUN}", "kfp_02_run_metrics", click=["metrics", "Visualization"])
    shot(page, "/runs", "kfp_03_runs_list")
    shot(page, "/pipelines", "kfp_04_pipelines")
    b.close()
