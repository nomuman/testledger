from selenium import webdriver
from selenium.webdriver.support.ui import WebDriverWait


def test_selenium_checkout():
    driver = webdriver.Chrome()
    driver.get("https://example.invalid/cart")
    WebDriverWait(driver, 10).until(lambda d: d.title)
