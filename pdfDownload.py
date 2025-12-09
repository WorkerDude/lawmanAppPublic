import win32gui
import win32con
import time
import os
import logging
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

# === Модуль работы с окнами Windows ===
def find_window(title_part):
    """Находит окна, содержащие заданную часть текста в заголовке."""
    def callback(hwnd, hwnd_list):
        if title_part in win32gui.GetWindowText(hwnd):
            hwnd_list.append(hwnd)
        return True

    hwnd_list = []
    win32gui.EnumWindows(callback, hwnd_list)
    return hwnd_list

def minimize_browser(title_part="kad"):
    """Минимизирует окна браузера по частичному совпадению названия."""
    hwnds = find_window(title_part)
    for hwnd in hwnds:
        win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)

# === Настройка браузера ===
def setup_browser():
    """Создаёт и возвращает экземпляр Selenium WebDriver."""
    project_folder = os.path.dirname(os.path.abspath(__file__))
    download_folder = os.path.join(project_folder, "results", "pdf")
    os.makedirs(download_folder, exist_ok=True)

    options = Options()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-infobars")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-gpu")
    options.add_experimental_option("prefs", {
        "download.default_directory": download_folder,
        "download.prompt_for_download": False,
        "plugins.always_open_pdf_externally": True
    })

    try:
        driver = webdriver.Chrome(options=options)
        return driver, download_folder
    except Exception as e:
        logging.error(f"Ошибка при запуске WebDriver: {e}")
        return None, None

def download_pdfs(driver, urls):
    """Загружает PDF-файлы по указанным URL в одном браузере."""
    for url in urls:
        try:
            driver.get(url)
            minimize_browser()
            time.sleep(10)  # Ждём завершения загрузки
        except Exception as e:
            logging.error(f"Ошибка при загрузке URL {url}: {e}")
