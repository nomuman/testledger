import time

from appium import webdriver


def test_appium_login():
    driver = webdriver.Remote("http://localhost:4723", options={})
    time.sleep(2)
    driver.find_element("id", "login").click()
