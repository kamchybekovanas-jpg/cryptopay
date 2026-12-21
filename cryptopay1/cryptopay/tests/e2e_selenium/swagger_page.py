"""Page Object для Swagger UI (страница /docs сервиса CryptoPay).

Selenium-тесты работают с CryptoPay так же, как человек: открывают /docs,
нажимают Authorize, разворачивают нужный метод, жмут «Try it out»,
заполняют поля, нажимают «Execute» и читают ответ на странице.
Все поиски элементов собраны здесь, чтобы тесты читались как тест-кейсы.
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

SELECT_ALL = Keys.COMMAND if sys.platform == "darwin" else Keys.CONTROL


@dataclass
class ApiResponse:
    status: int
    body: dict | list

    def __getitem__(self, key):
        return self.body[key]


class SwaggerPage:
    def __init__(self, driver: WebDriver, base_url: str, timeout: float = 20, delay: float = 0.0):
        self.driver = driver
        self.base_url = base_url.rstrip("/")
        self.wait = WebDriverWait(driver, timeout)
        self.delay = delay  # пауза после каждого запроса, чтобы на демонстрации было видно

    # --- страница ---

    def open(self) -> None:
        self.driver.get(f"{self.base_url}/docs")
        self.wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".swagger-ui .info .title")))
        self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".swagger-ui .opblock")))

    @property
    def title(self) -> str:
        return self.driver.find_element(By.CSS_SELECTOR, ".swagger-ui .info .title").text

    def operation_paths(self) -> list[str]:
        """Пути всех методов, которые показывает Swagger, например /api/v1/payments."""
        elements = self.driver.find_elements(By.CSS_SELECTOR, ".swagger-ui .opblock .opblock-summary-path")
        return [e.get_attribute("data-path") for e in elements]

    # --- авторизация (заголовок X-API-Key) ---

    def authorize(self, api_key: str) -> None:
        self._click(self.driver.find_element(By.CSS_SELECTOR, ".swagger-ui .auth-wrapper button.authorize"))
        field = self.wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".modal-ux input")))
        self._type(field, api_key)
        self._click(self.driver.find_element(By.CSS_SELECTOR, ".modal-ux .auth-btn-wrapper button.authorize"))
        self._click(self.wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, ".modal-ux button.btn-done"))))
        self.wait.until(EC.invisibility_of_element_located((By.CSS_SELECTOR, ".modal-ux")))

    # --- вызов метода API через интерфейс Swagger ---

    def call(self, method: str, path: str, params: dict | None = None, body: dict | None = None) -> ApiResponse:
        block = self._open_operation(method, path)

        try_out = block.find_elements(By.CSS_SELECTOR, "button.try-out__btn")
        if try_out and "cancel" not in try_out[0].get_attribute("class"):
            self._click(try_out[0])
            self.wait.until(lambda d: block.find_elements(By.CSS_SELECTOR, "button.execute"))

        for name, value in (params or {}).items():
            field = block.find_element(By.CSS_SELECTOR, f"tr[data-param-name='{name}'] input")
            self._type(field, str(value))

        if body is not None:
            textarea = block.find_element(By.CSS_SELECTOR, "textarea.body-param__text")
            self._type(textarea, json.dumps(body, ensure_ascii=False))

        # Убрать ответ прошлого запроса, чтобы дождаться именно нового
        for button in block.find_elements(By.CSS_SELECTOR, "button.btn-clear"):
            self._click(button)
        self.wait.until(lambda d: not block.find_elements(By.CSS_SELECTOR, ".live-responses-table"))

        self._click(block.find_element(By.CSS_SELECTOR, "button.execute"))
        status_cell = self.wait.until(lambda d: self._live_status(block))
        status = int(status_cell.split()[0])
        response = block.find_element(By.CSS_SELECTOR, ".live-responses-table .response")
        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", response)
        text = response.find_element(
            By.CSS_SELECTOR, ".response-col_description .highlight-code pre"
        ).get_attribute("textContent")
        if self.delay:
            time.sleep(self.delay)
        return ApiResponse(status=status, body=json.loads(text) if text.strip() else {})

    # --- служебное ---

    def _open_operation(self, method: str, path: str) -> WebElement:
        xpath = (f"//div[contains(@class,'opblock-{method.lower()}')]"
                 f"[.//*[contains(@class,'opblock-summary-path') and @data-path='{path}']]")
        block = self.wait.until(EC.presence_of_element_located((By.XPATH, xpath)))
        if "is-open" not in block.get_attribute("class"):
            self._click(block.find_element(By.CSS_SELECTOR, ".opblock-summary"))
            self.wait.until(lambda d: "is-open" in block.get_attribute("class"))
            self.wait.until(lambda d: block.find_elements(By.CSS_SELECTOR, ".opblock-body"))
        return block

    @staticmethod
    def _live_status(block: WebElement) -> str | None:
        cells = block.find_elements(By.CSS_SELECTOR, ".live-responses-table .response .response-col_status")
        text = cells[0].text.strip() if cells else ""
        return text if text[:3].isdigit() else None

    def _click(self, element: WebElement) -> None:
        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
        element.click()

    def _type(self, element: WebElement, text: str) -> None:
        """Полностью заменить текст в поле. clear() не подходит: React не видит изменения."""
        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
        element.click()
        element.send_keys(SELECT_ALL, "a")
        element.send_keys(Keys.DELETE)
        element.send_keys(text)
