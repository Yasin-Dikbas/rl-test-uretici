"""Browser tests: the running application is driven with Selenium and Edge."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parents[1]
SCREENSHOTS = os.environ.get("SCREENSHOT_DIR")


@pytest.fixture(scope="module")
def url():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless=true"]
    process = subprocess.Popen(
        [*command, f"--server.port={port}"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(100):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.2)
    yield f"http://127.0.0.1:{port}"
    process.terminate()
    process.wait()


@pytest.fixture(scope="module")
def browser():
    options = webdriver.EdgeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1400,1300")
    try:
        driver = webdriver.Edge(options=options)
    except WebDriverException as error:
        pytest.skip(f"Edge is not available: {error.msg}")
    yield driver
    driver.quit()


def wait_for_text(browser, text: str) -> None:
    WebDriverWait(browser, 60).until(
        lambda d: text in d.find_element(By.TAG_NAME, "body").text, f"{text!r} did not appear"
    )


def click(browser, xpath: str) -> None:
    element = WebDriverWait(browser, 30).until(lambda d: d.find_element(By.XPATH, xpath))
    browser.execute_script("arguments[0].scrollIntoView({block: 'center'})", element)
    time.sleep(0.5)
    element.click()


def capture(browser, name: str) -> None:
    if SCREENSHOTS:
        time.sleep(2)
        browser.save_screenshot(str(Path(SCREENSHOTS).resolve() / f"{name}.png"))


def test_graph_and_metrics_are_shown(browser, url):
    browser.get(url)
    wait_for_text(browser, "Kod analizi ve test üretimi")
    click(browser, "//*[@role='tab'][contains(., 'Graf')]")
    wait_for_text(browser, "düğüm")
    WebDriverWait(browser, 30).until(lambda d: d.find_elements(By.TAG_NAME, "iframe"))
    capture(browser, "graph")
    click(browser, "//label[contains(., 'Kontrol akış')]")
    wait_for_text(browser, "Düğümler kod satırlarını")
    capture(browser, "flow")
    click(browser, "//*[@role='tab'][contains(., 'Metrikler')]")
    capture(browser, "metrics")


def test_tests_are_generated(browser, url):
    browser.get(url)
    click(browser, "//*[@role='tab'][contains(., 'RL ile test')]")
    click(browser, "//button[contains(., 'Testleri üret ve ölç')]")
    wait_for_text(browser, "Test case listesi")
    body = browser.find_element(By.TAG_NAME, "body").text
    for label in ("Cover Rate", "Test sayısı", "Mutation Score", "Test süresi", "Compilation Rate"):
        assert label in body
    capture(browser, "result")


def test_uploaded_code_and_tests_are_measured(browser, url, tmp_path, grade_source):
    code, tests = tmp_path / "grade.py", tmp_path / "test_grade.py"
    code.write_text(grade_source, encoding="utf-8")
    tests.write_text(
        "from grade import grade\n\ndef test_pass():\n    assert grade(70) == 'pass'\n",
        encoding="utf-8",
    )
    browser.get(url)
    click(browser, "//label[contains(., 'Dosya yükle')]")
    WebDriverWait(browser, 30).until(
        lambda d: len(d.find_elements(By.CSS_SELECTOR, "input[type=file]")) == 2
    )
    browser.find_elements(By.CSS_SELECTOR, "input[type=file]")[0].send_keys(str(code))
    wait_for_text(browser, "grade.py")
    browser.find_elements(By.CSS_SELECTOR, "input[type=file]")[1].send_keys(str(tests))
    wait_for_text(browser, "test_grade.py")
    click(browser, "//*[@role='tab'][contains(., 'RL ile test')]")
    click(browser, "//button[contains(., 'Testleri üret ve ölç')]")
    wait_for_text(browser, "Yüklenen testler")
    wait_for_text(browser, "Test case listesi")
    capture(browser, "upload")


def test_uploaded_project_is_measured(browser, url, tmp_path):
    folder = ROOT / "docs" / "ornek" / "magaza_projesi"
    archive = shutil.make_archive(str(tmp_path / "magaza_projesi"), "zip", folder)
    browser.get(url)
    click(browser, "//label[contains(., 'Dosya yükle')]")
    upload = WebDriverWait(browser, 30).until(
        lambda d: d.find_element(By.CSS_SELECTOR, "input[type=file]")
    )
    upload.send_keys(archive)
    wait_for_text(browser, "3 kod dosyası, 1 test dosyası bulundu.")
    click(browser, "//*[@role='tab'][contains(., 'RL ile test')]")
    click(browser, "//button[contains(., 'Testleri üret ve ölç')]")
    wait_for_text(browser, "Dosya bazında sonuçlar")
    wait_for_text(browser, "Test case listesi")
    capture(browser, "project")


@pytest.mark.parametrize(
    ("path", "text"), [("batch", "Toplu testi başlat"), ("model", "Karşılaştırma")]
)
def test_other_pages_open_in_browser(browser, url, path, text):
    browser.get(f"{url}/{path}")
    wait_for_text(browser, text)
    capture(browser, path)
