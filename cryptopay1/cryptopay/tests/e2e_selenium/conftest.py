"""Общая подготовка Selenium-тестов.

По умолчанию тесты сами запускают CryptoPay на свободном порту
(кошелёк в памяти, база в памяти) и останавливают его в конце.

Переменные окружения:
  CRYPTOPAY_BASE_URL  проверять уже запущенный сервис, например Codespaces
                      с настоящим Bitcoin Core: https://<имя>-8000.app.github.dev
  CRYPTOPAY_API_KEY   ключ X-API-Key для этого сервиса (по умолчанию selenium-key)
  CRYPTOPAY_HEADLESS  1 — браузер без окна (по умолчанию окно видно)
  CRYPTOPAY_UI_DELAY  пауза в секундах после каждого запроса, для показа (по умолчанию 0)
  CHROME_BINARY, CHROMEDRIVER_PATH, CRYPTOPAY_CHROME_ARGS — если Chrome стоит нестандартно
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("selenium", reason="pip install -r requirements-selenium.txt")

from selenium import webdriver  # noqa: E402
from selenium.common.exceptions import WebDriverException  # noqa: E402
from selenium.webdriver.chrome.service import Service  # noqa: E402

from tests.e2e_selenium.swagger_page import SwaggerPage  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_until_up(url: str, proc: subprocess.Popen, log: Path, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            pytest.fail(f"CryptoPay не запустился. Лог:\n{log.read_text(encoding='utf-8', errors='replace')}")
        try:
            with urllib.request.urlopen(f"{url}/api/v1/health", timeout=2) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(0.3)
    pytest.fail(f"CryptoPay не ответил за {timeout} с. Лог: {log}")


@pytest.fixture(scope="session")
def api_key() -> str:
    return os.environ.get("CRYPTOPAY_API_KEY", "selenium-key")


@pytest.fixture(scope="session")
def base_url(api_key):
    external = os.environ.get("CRYPTOPAY_BASE_URL")
    if external:
        yield external.rstrip("/")
        return

    ARTIFACTS.mkdir(exist_ok=True)
    log_path = ARTIFACTS / "server.log"
    port = _free_port()
    env = {
        **os.environ,
        "WALLET_BACKEND": "memory",
        "DB_PATH": ":memory:",
        "API_KEYS": f"selenium-shop:{api_key}",
        "DEMO_MODE": "true",
        "PYTHONIOENCODING": "utf-8",
    }
    app = os.environ.get("CRYPTOPAY_APP", "app.main:app")
    with open(log_path, "w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", app, "--host", "127.0.0.1", "--port", str(port)],
            cwd=PROJECT_ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
    url = f"http://127.0.0.1:{port}"
    try:
        _wait_until_up(url, proc, log_path)
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture(scope="session")
def driver():
    options = webdriver.ChromeOptions()
    if os.environ.get("CRYPTOPAY_HEADLESS", "0") == "1":
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1400,1000")
    options.add_argument("--lang=ru")
    for arg in os.environ.get("CRYPTOPAY_CHROME_ARGS", "").split():
        options.add_argument(arg)
    if os.environ.get("CHROME_BINARY"):
        options.binary_location = os.environ["CHROME_BINARY"]

    service_args = ["--disable-build-check"] if os.environ.get("CHROMEDRIVER_PATH") else None
    service = Service(executable_path=os.environ.get("CHROMEDRIVER_PATH"), service_args=service_args)
    try:
        drv = webdriver.Chrome(options=options, service=service)
    except WebDriverException as exc:
        pytest.skip(f"Не удалось запустить Chrome для Selenium: {exc.msg}")
    yield drv
    drv.quit()


@pytest.fixture(scope="session")
def swagger(driver, base_url) -> SwaggerPage:
    page = SwaggerPage(driver, base_url, delay=float(os.environ.get("CRYPTOPAY_UI_DELAY", "0")))
    page.open()
    return page


@pytest.fixture(autouse=True)
def screenshot_after_test(request, driver):
    """Скриншот после каждого тест-кейса: tests/e2e_selenium/artifacts/<имя теста>.png"""
    yield
    ARTIFACTS.mkdir(exist_ok=True)
    driver.save_screenshot(str(ARTIFACTS / f"{request.node.name}.png"))
