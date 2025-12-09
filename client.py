import sys
import os
from cryptography.fernet import Fernet
from urllib.parse import urlparse
from PyQt5.QtWidgets import (
    QApplication, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QLabel, QMessageBox, QToolTip,
    QDialog, QGroupBox, QDateEdit, QFormLayout, QComboBox, QTextEdit,
    QWidget, QTabWidget, QTextBrowser
)
from PyQt5.QtCore import QDate, Qt, QThread, pyqtSignal, pyqtSlot, QUrl, QTimer
from PyQt5.QtGui import QIntValidator, QDesktopServices
import requests
import configparser
import httpx
import qasync
import asyncio
import re
from pathlib import Path

from courts_data import courts_data
from text_parser import parse_case_info
from pdfDownload import setup_browser, download_pdfs
from validators import validate_case_number, is_valid_participant, is_valid_date


SECRET_KEY = b"Anao87NdX1TQaggpA601u3tCYUn78sAkMY4UYoRQW2s="
fernet = Fernet(SECRET_KEY)

def encrypt_key(key):
    if key:
        return fernet.encrypt(key.encode()).decode()
    return None


def get_api_key():
    """
    Считывает API-ключ из файла конфигурации.

    Функция использует модуль configparser для чтения файла 'config.cfg',
    в котором хранятся параметры конфигурации. Она ищет секцию 'API' и
    извлекает значение ключа 'key'.

    Возвращает:
        str: Значение API-ключа из конфигурационного файла.
А50-5568/2008
    Пример содержимого файла config.cfg:
        [API]
        key = your_api_key
    """
   # config = configparser.ConfigParser()
   # config.read('config.cfg')
   #return {
   #    "api_key": config.get('API', 'key', fallback=None),
   #    "gpt_key": config.get('GPT', 'key', fallback=None)
   #}
    if getattr(sys, 'frozen', False):
        # Программа запущена из .exe, используем временный путь
        base_path = sys._MEIPASS
    else:
        # Обычный запуск — используем текущую директорию
        base_path = os.path.abspath(".")

    config_path = os.path.join(base_path, "config.cfg")

    config = configparser.ConfigParser()
    config.read(config_path)

    return {
        "api_key": config.get('API', 'key', fallback=None),
        "gpt_key": config.get('GPT', 'key', fallback=None)
    }


# noinspection PyShadowingNames
def send_key_to_server(api_key):
    """
    Отправляет API-ключ на сервер.

    Функция отправляет POST-запрос на локальный сервер по адресу 'http://127.0.0.1:5000'
    с данными, содержащими API-ключ. Сервер должен обработать ключ и вернуть ответ.

    Аргументы:
        api_key (str): API-ключ, который нужно отправить.

    Пример данных для отправки:
        {
            'api_key': 'your_api_key'
        }

    Пример ответа от сервера (формат JSON):
        {
            "status": "success",
            "message": "API key received successfully!"
        }
    """
    url = "http://192.168.99.4:5001" # Настоящий Адрес сервера - http://192.168.88.80:5001 . Локальный (Рома) - http://192.168.89.61:5001
    encrypted_keys = {
        "api_key": encrypt_key(api_key["api_key"]),
        "gpt_key": encrypt_key(api_key["gpt_key"])
    }
    try:
        response = requests.post(url, json=encrypted_keys)
        if response.status_code == 200:
            return response.json()
        else:
            return {"error": f"Ошибка {response.status_code}: {response.text}"}
    except requests.Timeout:
        return {"error": "Ошибка: Сервер не отвечает (превышено время ожидания)"}
    except requests.ConnectionError:
        return {"error": "Ошибка: Невозможно подключиться к серверу"}
    except requests.HTTPError as e:
        return {"error": f"HTTP ошибка {response.status_code}: {str(e)}"}
    except requests.RequestException as e:
        return {"error": f"Ошибка запроса: {str(e)}"}


# noinspection PyUnresolvedReferences
class WorkerThread(QThread):
    """
    Класс для выполнения сетевых запросов в отдельном потоке.

    Наследуется от QThread и предназначен для отправки POST-запросов на сервер,
    чтобы избежать блокировки основного пользовательского интерфейса.

    Сигналы:
        finished (pyqtSignal): Сигнал, передающий результат выполнения запроса (в виде словаря).
        error (pyqtSignal): Сигнал, передающий сообщение об ошибке (в виде строки).
    """
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, endpoint, data, server_url):
        """
        Инициализирует поток.

        Аргументы:
            endpoint (str): Конечная точка API (например, 'search_cases' или 'get_case_info').
            data (dict): Данные, которые будут отправлены в запросе (например, параметры поиска).
            server_url (str): URL сервера, на который будет отправлен запрос.
        """
        super().__init__()
        self.endpoint = endpoint
        self.data = data
        self.server_url = server_url

    def run(self):
        """
        Отправляет запрос к серверу в отдельном потоке.
        Отправляет POST-запрос на сервер и обрабатывает результат. Если запрос
        выполняется успешно, отправляет данные через сигнал `finished`. В случае
        ошибки отправляет сообщение через сигнал `error`.
        """
        try:
            response = requests.post(f"{self.server_url}/{self.endpoint}", json=self.data)
            if response.status_code == 200:
                self.finished.emit(response.json())
            else:
                self.error.emit(f"Ошибка {response.status_code}: {response.text}")
        except requests.Timeout:
            self.error.emit("Ошибка: Превышено время ожидания ответа от сервера")
        except requests.ConnectionError:
            self.error.emit("Ошибка: Невозможно подключиться к серверу")
        except requests.HTTPError as e:
            self.error.emit(f"HTTP ошибка {response.status_code}: {str(e)}")
        except requests.RequestException as e:
            self.error.emit(f"Ошибка запроса: {str(e)}")


# noinspection PyUnresolvedReferences
class DocumentOperationWorker(QThread):
    """
    Класс для выполнения локальных операций с документами в отдельном потоке.
    Для открытия и скачивания документов без блокировки UI.

    Сигналы:
        finished (pyqtSignal): Сигнал, передающий результат выполнения операции.
        error (pyqtSignal): Сигнал, передающий сообщение об ошибке.
    """
    finished = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, operation, case_info):
        """
        Инициализация потока.

        :param operation: Функция, выполняющая операцию (например, open_case_documents_from_details_window).
        :param case_info: JSON полученный методом get_case_info.
        """
        super().__init__()
        self.operation = operation
        self.case_info  = case_info

    @pyqtSlot()
    def run(self):
        """
        Выполняет операцию в отдельном потоке.
        """
        try:
            self.operation(self.case_info )  # Запуск переданной функции
            self.finished.emit()
        except Exception as e:
            self.finished.emit(str(e))


class ChatGPTWorker(QThread):
    finished = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, server_url, question):
        super().__init__()
        self.server_url = server_url
        self.question = question

    def run(self):
        """Запускает запрос в фоновом потоке."""
        try:
            response = requests.post(
                f"{self.server_url}/ask_gpt",
                json={"user_query": self.question},
                timeout=60
            )
            if response.status_code == 200:
                data = response.json()
                raw_text = data.get("response", "Ответ не получен.")
                if isinstance(raw_text, dict) and "value" in raw_text:
                    raw_text = raw_text["value"]
                self.finished.emit(raw_text)
            else:
                self.error.emit(f"Ошибка {response.status_code}: {response.text}")
        except requests.Timeout:
            self.error.emit("Ошибка: Превышено время ожидания ответа от сервера (таймаут).")
        except requests.ConnectionError:
            self.error.emit("Ошибка: Невозможно подключиться к серверу.")
        except requests.RequestException as e:
            self.error.emit(f"Ошибка запроса: {str(e)}")


# noinspection PyUnresolvedReferences
class ClientInterface(QDialog):
    """
    Класс для создания графического интерфейса клиента на основе PyQt5.
    """

    def __init__(self):
        super().__init__()
        self.server_url = "http://192.168.99.4:5001"  # Настоящий Адрес сервера - http://192.168.88.80:5001 . Локальный (Рома) - http://192.168.89.61:5001
        self.current_task = None
        self.selected_case_number = None
        self.balance_label = QLabel()
        self.page = 1
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle("Интерфейс для поиска дел")
        self.resize(1200, 700)
        self.setWindowFlags(Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint)
        self.layout = QVBoxLayout(self)
        self.tabs = QTabWidget()

        self.tab_search = QWidget()
        self.tab_chatgpt = QWidget()
        self.tabs.addTab(self.tab_search, "Обычный поиск")
        self.tabs.addTab(self.tab_chatgpt, "Спросить ChatGPT")

        self.init_search_tab()
        self.init_chatgpt_tab()
        self.tabs.currentChanged.connect(self.on_tab_changed)

        self.tabs.setCurrentIndex(1)

        self.layout.addWidget(self.tabs)
        self.setLayout(self.layout)

        self.set_styles()

        # Подсказки
        self.input_case_number.setToolTip("Введите номер дела в формате А50-5568/2008.")
        self.input_court_name.setToolTip("Выберите суд. Например, АС Пермского края.")
        self.input_participants.setToolTip("Введите имена участников дела.")
        self.input_date_from.setToolTip("Выберите начальную дату диапазона поиска.")
        self.input_date_to.setToolTip("Выберите конечную дату диапазона поиска.")
        self.search_button.setToolTip("Нажмите, чтобы начать поиск дел по заданным параметрам.")
        self.page_input.setToolTip("Введите номер страницы (страница содержит до 25 кейсов).")
        self.prev_button.setToolTip("Нажмите, чтобы перейти на предыдущую страницу.")
        self.next_button.setToolTip("Нажмите, чтобы перейти на следующую страницу.")
        self.show_info_button.setToolTip("Нажмите, чтобы получить подробную информацию о выделенном в таблице деле.")
        self.help_button.setToolTip("Нажмите, чтобы открыть справку о программе.")

        self.input_chatgpt.setToolTip("Введите свой вопрос для ChatGPT.")
        self.ask_button.setToolTip("Нажмите, чтобы отправить свой вопрос для ChatGPT.")

    def on_tab_changed(self, index):
        if self.tabs.widget(index) == self.tab_chatgpt:
            self.input_chatgpt.setFocus()
        else:
            self.input_participants.setFocus()

    def init_search_tab(self):
        self.search_layout = QVBoxLayout()
        self.create_filters()
        self.create_table()
        self.create_search_buttons()
        self.create_pagination()
        self.tab_search.setLayout(self.search_layout)

    def init_chatgpt_tab(self):
        layout = QVBoxLayout()

        self.input_chatgpt = QTextEdit()
        self.input_chatgpt.setObjectName("input_chatgpt")  # Указываем имя объекта
        self.input_chatgpt.setPlaceholderText("Введите ваш вопрос...")
        self.input_chatgpt.setMinimumHeight(50)  # Увеличиваем высоту поля ввода
        self.input_chatgpt.setAlignment(Qt.AlignLeft | Qt.AlignTop)  # Выравниваем текст влево и вверх
        layout.addWidget(self.input_chatgpt)

        self.ask_button = QPushButton("Задать вопрос")
        self.ask_button.clicked.connect(self.ask_chatgpt)
        self.input_chatgpt.setAcceptRichText(False)  # Отключаем форматирование текста
        layout.addWidget(self.ask_button)

        self.chatgpt_response = QTextBrowser()
        self.chatgpt_response.setObjectName("chatgpt_response")  # Указываем имя объекта
        self.chatgpt_response.setOpenExternalLinks(True)
        self.chatgpt_response.setMinimumHeight(465)  # Увеличиваем высоту вывода
        layout.addWidget(self.chatgpt_response)

        self.help_button_chatgpt = QPushButton("Справка")
        self.help_button_chatgpt.setFixedSize(110, 35)
        self.help_button_chatgpt.clicked.connect(self.show_chatgpt_help)
        layout.addWidget(self.help_button_chatgpt)

        self.tab_chatgpt.setLayout(layout)

    def ask_chatgpt(self):
        """Отправляет запрос пользователя в фоновом потоке, чтобы не зависал UI."""
        question = self.input_chatgpt.toPlainText().strip()
        if not question:
            self.chatgpt_response.setText("Введите вопрос перед отправкой.")
            return

        self.chatgpt_response.setText("Запрос отправляется...")
        QApplication.setOverrideCursor(Qt.BusyCursor)

        # Создаем и запускаем фоновый поток
        self.worker = ChatGPTWorker(self.server_url, question)
        self.worker.finished.connect(self.on_chatgpt_response)
        self.worker.error.connect(self.on_chatgpt_error)
        self.worker.start()

    def on_chatgpt_response(self, response_text):
        """Вызывается, когда получен ответ от ChatGPT."""
        QApplication.restoreOverrideCursor()
        self.chatgpt_response.setText(response_text)

    def on_chatgpt_error(self, error_message):
        """Вызывается при ошибке запроса."""
        QApplication.restoreOverrideCursor()
        QMessageBox.critical(self, "Ошибка", error_message)
        self.chatgpt_response.setText("Не удалось выполнить запрос.")

    def create_filters(self):
        filter_group = QGroupBox("Фильтры поиска")
        filter_layout = QFormLayout()

        self.input_case_number = QLineEdit()
        self.input_case_number.setPlaceholderText("Например, А50-5568/2008")

        self.input_court_name = QComboBox()
        self.input_court_name.setPlaceholderText("Выберите название суда")
        self.court_names = list(courts_data.values())
        self.input_court_name.addItems(self.court_names)
        self.input_court_name.setCurrentIndex(0)

        self.input_participants = QLineEdit()
        self.input_participants.setPlaceholderText("Введите участников дела")

        self.input_date_from = QDateEdit()
        self.input_date_from.setDisplayFormat("dd.MM.yyyy")
        self.input_date_from.setCalendarPopup(True)
        self.input_date_from.setDate(QDate(2000, 1, 1))

        self.input_date_to = QDateEdit()
        self.input_date_to.setDisplayFormat("dd.MM.yyyy")
        self.input_date_to.setCalendarPopup(True)
        self.input_date_to.setDate(QDate.currentDate())

        filter_layout.addRow("Номер дела:", self.input_case_number)
        filter_layout.addRow("Название суда:", self.input_court_name)
        filter_layout.addRow("Участники дела:", self.input_participants)
        filter_layout.addRow("Дата от:", self.input_date_from)
        filter_layout.addRow("Дата до:", self.input_date_to)

        filter_group.setLayout(filter_layout)
        self.search_layout.addWidget(filter_group)

    def create_table(self):
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Номер дела", "Название суда", "Имя судьи", "Дата", "Участники"])
        self.table.setColumnWidth(1, 250)  # Устанавливаем фиксированную ширину 250 пикселей для "Название суда"
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.search_layout.addWidget(self.table)

    def create_search_buttons(self):
        button_layout = QHBoxLayout()
        self.search_button = QPushButton("Поиск")
        self.show_info_button = QPushButton("Показать информацию о деле")
        button_layout.addStretch()
        button_layout.addWidget(self.search_button)
        button_layout.addWidget(self.show_info_button)
        self.search_layout.addLayout(button_layout)

        self.search_button.clicked.connect(lambda: asyncio.create_task(self.search_with_filters()))
        self.show_info_button.clicked.connect(self.get_selected_case_info)

    def create_pagination(self):
        pagination_layout = QHBoxLayout()
        pagination_layout.setSpacing(0)

        # Кнопка "Справка" слева
        self.help_button = QPushButton("Справка")
        pagination_layout.addWidget(self.help_button)
        self.help_button.clicked.connect(self.show_full_help)

        pagination_layout.addStretch()
        page_controls_layout = QHBoxLayout()

        self.prev_button = QPushButton("←")
        self.prev_button.setFixedWidth(50)
        self.prev_button.clicked.connect(lambda: asyncio.create_task(self.prev_page()))
        page_controls_layout.addWidget(self.prev_button)

        self.page_input = QLineEdit(str(self.page))
        self.page_input.setFixedWidth(60)
        self.page_input.setAlignment(Qt.AlignCenter)
        self.page_input.setValidator(QIntValidator())
        self.page_input.setObjectName("manualPageInput")
        self.page_input.editingFinished.connect(self.manual_page_change)
        page_controls_layout.addWidget(self.page_input)

        self.next_button = QPushButton("→")
        self.next_button.setFixedWidth(50)
        self.next_button.clicked.connect(lambda: asyncio.create_task(self.next_page()))
        page_controls_layout.addWidget(self.next_button)

        pagination_layout.addLayout(page_controls_layout)  # Добавляем центрированный блок в основной layout
        pagination_layout.addStretch()  # Растяжение справа, чтобы центрировать блок управления страницами

        self.balance_label = QLabel("Баланс: Загрузка...")
        pagination_layout.addWidget(self.balance_label)
        self.search_layout.addLayout(pagination_layout)

        self.search_layout.addLayout(pagination_layout)

    async def prev_page(self):
        if self.page > 1:
            self.page -= 1
            self.page_input.setText(str(self.page))
            await self.search_with_filters()

    async def next_page(self):
        self.page += 1
        self.page_input.setText(str(self.page))
        await self.search_with_filters()

    def manual_page_change(self):
        """Обработка изменения номера страницы вручную."""
        try:
            new_page_text = self.page_input.text().strip()
            new_page = int(new_page_text)

            if new_page > 0:
                self.page = new_page
                asyncio.create_task(self.search_with_filters()) #При ручном изменении срабатывает "Поиск был отменён. (_search_with_filters)", при нажатии кнопки "Поиск" это нормально.
            else:
                self.page_input.setText(str(self.page))
        except ValueError:
            print("Ошибка ввода номера страницы. Возврат к текущей странице.")
            self.page_input.setText(str(self.page))  # Вернуть к текущей странице в случае ошибки

    def set_styles(self):
        """Применяет стили к элементам интерфейса."""
        self.setStyleSheet(
            """
            QPushButton {
                background-color: #009b7b;
                color: white;
                border: none;
                border-radius: 12px;
                padding: 10px 18px;
                font-size: 14px;
                font-weight: bold;
                box-shadow: 2px 2px 5px rgba(0, 0, 0, 0.2);
            }
            QPushButton:hover {
                background-color: #007b63;
            }
            QPushButton:pressed {
                background-color: #005f4f;
            }
            QPushButton:disabled {
                background-color: #a9a9a9;
                color: #e0e0e0;
            }
            QLineEdit, QDateEdit, QComboBox {
                border: 1px solid #ccc;
                border-radius: 10px;
                padding: 1px 10px;
                background-color: #f8f8f8;
                font-size: 14px;
            }
            QLineEdit#manualPageInput {
                padding: 8px 18px;
            }
            QLineEdit:focus, QDateEdit:focus, QComboBox:focus {
                border-color: #009b7b;
                background-color: white;
            }
            QDateEdit::drop-down, QComboBox::drop-down {
                border: none;
                width: 20px;
                background: #ddd;
                border-top-right-radius: 10px;
                border-bottom-right-radius: 10px;
            }
            QComboBox QAbstractItemView {
                border: 1px solid #009b7b;
                selection-background-color: #009b7b;
            }

            QTextEdit, QTextBrowser {
                border: 1px solid #778899;
                border-radius: 10px;
                padding: 8px;
                font-size: 14px;
                background-color: #ffffff;
            }

            QTextEdit:focus, QTextBrowser:focus {
                border: 1px solid #009b7b;
            }
            """
        )

    def send_request(self, endpoint, data):
        """
        Отправляет POST-запрос на сервер с указанными данными.
        : endpoint: str - Вызываемый метод на Сервере (например, 'search_cases' или 'get_case_info').
        : data: dict - JSON-данные, которые отправляются на сервер.
        :return: dict - Ответ сервера в формате JSON, либо сообщение об ошибке.
        """
        try:
            print(f"Отправка на сервер: {data}")
            response = requests.post(f"{self.server_url}/{endpoint}", json=data)
            if response.status_code == 200:
                return response.json() # Возвращаем JSON-ответ при успешном запросе
            else:
                return {"error": f"Ошибка {response.status_code}: {response.text}"}
        except requests.Timeout:
            return {"error": "Ошибка: превышено время ожидания ответа от сервера"}
        except ConnectionError:
            return {"error": "Ошибка: невозможно подключиться к серверу"}
        except requests.RequestException as e:
            return {"error": f"Ошибка запроса: {str(e)}"}

    def validate_filters(self):
        """Проверяет наличие нелегальных символов в полях для фильтров."""
        # Регулярное выражение для проверки: только кириллица, цифры, "-", "/"
        pattern = re.compile(r'^[А-Яа-яЁё0-9\-/\s]*$')

        # Поля для проверки
        fields = [
            (self.input_case_number, "Номер дела"),
            (self.input_participants, "Участники дела"),
            (self.input_date_from, "Дата от (ручной ввод)"),
            (self.input_date_to, "Дата до (ручной ввод)")
        ]

        for field, name in fields:
            text = field.text().strip()
            if text and not pattern.match(text):
                QToolTip.showText(field.mapToGlobal(field.rect().topLeft()),
                                  f"Поле \"{name}\" содержит недопустимые символы. Используйте только кириллицу, цифры, '-', '/'.")
                return False

        return True

    def on_search_finished(self, response):
        """Обрабатывает результат поиска."""
        QApplication.restoreOverrideCursor()
        if "error" in response:
            self.show_error(f"Ошибка поиска: {response['error']}")
        else:
            self.populate_case_table(response)

    def on_search_error(self, error_message):
        """Обрабатывает ошибки, возникшие во время поиска."""
        QApplication.restoreOverrideCursor()
        self.show_error(f"Ошибка поиска: {error_message}")

    async def send_api_key(self):
        """Асинхронная отправка API-ключа на сервер."""
        api_key = get_api_key()  # Получаем API-ключ
        url = f"{self.server_url}/"
        data = {"api_key": api_key}

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url, json=data)
                response.raise_for_status()
                print("API-ключ успешно отправлен.")
                return True  # Успешная отправка
        except httpx.RequestError:
            print("Не удалось отправить API-ключ на сервер.")
            return False  # Ошибка отправки

    async def search_with_filters(self):
        """
        Асинхронный метод для поиска судебных дел с фильтрами.
        1. Получает данные из полей ввода (номер дела, судья, участники, даты).
        2. Выполняет валидацию введённых данных (проверяет корректность форматов).
        3. Отменяет предыдущий поисковый запрос, если пользователь отправил новый запрос.
        4. Запускает новый асинхронный поиск с фильтрами.
        """

        # Получаем данные из полей
        case_number = self.input_case_number.text().strip()
        participants = self.input_participants.text().strip()
        date_from_manual = self.input_date_from.text().strip()
        date_to_manual = self.input_date_to.text().strip()

        # Проверяем номер дела (пустой ввод допустим)
        if case_number and not validate_case_number(case_number):
            QMessageBox.warning(self, "Ошибка", "Номер дела введён некорректно!")
            return

        # Проверяем участников (пустой ввод допустим)
        if participants and not is_valid_participant(participants):
            QMessageBox.warning(self, "Ошибка", "Имя участника введено некорректно!")
            return

        # Проверяем даты (пустой ввод допустим)
        if date_from_manual and not is_valid_date(date_from_manual):
            QMessageBox.warning(self, "Ошибка", "Дата 'С' введена некорректно! Используйте формат ДД.ММ.ГГГГ.")
            return

        # Проверяем даты (если введены, они должны соответствовать формату ДД.ММ.ГГГГ)
        if date_to_manual and not is_valid_date(date_to_manual):
            QMessageBox.warning(self, "Ошибка", "Дата 'ПО' введена некорректно! Используйте формат ДД.ММ.ГГГГ.")
            return

        # Если ранее запущенный поиск ещё выполняется, отменяем его перед началом нового
        if hasattr(self, 'current_task') and self.current_task:
            self.current_task.cancel()  # Отмена предыдущей задачи

        # Создаём новую асинхронную задачу для выполнения поиска
        self.current_task = asyncio.create_task(self._search_with_filters())
        try:
            await self.current_task  # Ожидаем завершения
        except asyncio.CancelledError:
            print("Поиск был отменён")  # Логгируем отмену задачи
        finally:
            self.current_task = None  # Сбрасываем задачу после завершения

    async def _search_with_filters(self):
        """
        Асинхронный метод для выполнения поиска судебных дел с указанными фильтрами.
        1. Формирует словарь `filters` с параметрами поиска.
        2. Устанавливает курсор ожидания перед началом запроса.
        3. Выполняет асинхронный HTTP-запрос к серверу для получения данных.
        4. Обрабатывает возможные ошибки (проблемы с подключением, ошибки HTTP).
        5. Восстанавливает курсор после завершения запроса.
        """
        filters = {
            "CaseNumber": self.input_case_number.text().strip(),
            "courts": next((key for key, value in courts_data.items() if value == self.input_court_name.currentText()),
                           None),
            "participant": self.input_participants.text().strip(),
            "startDate": self.input_date_from.date().toString("dd.MM.yyyy"),
            "finishDate": self.input_date_to.date().toString("dd.MM.yyyy"),
            "page": self.page,
        }

        timeout = httpx.Timeout(
            connect=8.0,  # Максимум 8 секунд на установку TCP-соединения с сервером
            read=15.0,  # Максимум 15 секунд ожидания ответа (получения данных от сервера)
            write=8.0,  # Максимум 8 секунд на отправку запроса (передачу данных)
            pool=8.0  # Максимум 8 секунд ожидания свободного подключения из пула соединений
        )

        QApplication.setOverrideCursor(Qt.BusyCursor)
        try:
            # Создаём асинхронный запрос
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(f"{self.server_url}/search_cases", json=filters)
                response.raise_for_status()
                data = response.json()
                self.populate_case_table(data)
        except asyncio.CancelledError:
            print("Поиск был отменён. (_search_with_filters)")
        except httpx.TimeoutException:
            self.show_error("Ошибка: превышено время ожидания ответа от сервера.")
        except httpx.ConnectError:
            self.show_error("Ошибка: невозможно подключиться к серверу.")
        except httpx.HTTPStatusError as e:
            self.show_error(f"HTTP ошибка {e.response.status_code}: {e.response.text}")
        except httpx.HTTPError as e:
            self.show_error(f"Ошибка запроса: {str(e)}")
        finally:
            QApplication.restoreOverrideCursor()

    def populate_case_table(self, cases):
        """
        Заполняет таблицу результатами поиска судебных дел и обновляет информацию о текущем балансе.
        1. Очищает таблицу перед заполнением.
        2. Извлекает список дел из ответа сервера.
        3. Обрабатывает и добавляет каждое дело в таблицу.
        4. Отображает всплывающую подсказку, если нет результатов по судье.
        5. Извлекает информацию о балансе и обновляет соответствующую метку.
        6. Обрабатывает возможные ошибки.
        """
        try:
            # Очистка таблицы
            self.table.setRowCount(0)

            # Извлечение результатов из cases
            results = cases.get("results", [])
            all_results = [case for res in results for case in res.get("Result", [])]

            # Обновляем таблицу дел
            for case in all_results:
                case["CaseNumber"] = case.pop("caseNumber") # Приводим ключ к правильному регистру

                case_number = case.get("CaseNumber", "Не указано")
                court_name = case.get("instance", "Не указано")
                judge_name = case.get("judge", "Не указано")
                start_date = case.get("date", "Не указано")

                # Обработка участников дела
                plaintiffs = ", ".join(p.get("name", "Не указано") for p in case.get("plaintiff", []))
                respondents = ", ".join(r.get("name", "Не указано") for r in case.get("respondent", []))
                participants_list = []
                if plaintiffs:  # Добавляем "Истцы: ..." только если есть истцы
                    participants_list.append(f"Истцы: {plaintiffs}")
                if respondents:  # Добавляем "Ответчики: ..." если есть ответчики
                    participants_list.append(f"Ответчики: {respondents}")
                all_participants = ";\n".join(participants_list) if participants_list else "Не указано"

                # Добавление строки в таблицу
                row = self.table.rowCount()
                self.table.insertRow(row)
                self.table.setItem(row, 0, QTableWidgetItem(case_number))
                self.table.setItem(row, 1, QTableWidgetItem(court_name))
                self.table.setItem(row, 2, QTableWidgetItem(judge_name))
                self.table.setItem(row, 3, QTableWidgetItem(start_date))

                # Создаём ячейку с участниками дела, добавляем выравнивание и подсказку
                participant_item = QTableWidgetItem(all_participants)
                participant_item.setTextAlignment(Qt.AlignTop)
                participant_item.setToolTip(all_participants)
                self.table.setItem(row, 4, participant_item)

            # Извлечение данных баланса
            all_balance = [res.get("inquiry") for res in results if res.get("inquiry")]
            if all_balance:
                inquiry_data = all_balance[0]  # Берем первый объект из списка
                balance = inquiry_data.get("balance")
                price_per_request = inquiry_data.get("price")
            else:
                balance = price_per_request = None

            # Обновление информации о балансе
            if balance is not None and price_per_request and price_per_request > 0:
                #remaining_attempts = int(balance / price_per_request)
                self.balance_label.setText(
                    #f"Баланс: {balance:.2f}, оставшееся количество использований: {remaining_attempts}")
                    f"Баланс: {balance:.2f}")
            else:
                self.balance_label.setText("Баланс: Нет данных")

        except Exception as e:
            print("Ошибка при заполнении таблицы:", str(e))
            self.balance_label.setText("Баланс: Ошибка получения данных")

    def get_selected_case_info(self):
        """
        Получает информацию о выбранном деле.
        1. Проверяет, выбрана ли строка в таблице.
        2. Если строка выбрана, передаёт её индекс методу get_case_info_from_selection().
        """
        selected_items = self.table.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "Внимание", "Выберите строку из таблицы.")
            return

        row = self.table.currentRow()
        self.get_case_info_from_selection(row, 0)

    def on_case_info_finished(self, response):
        """
        Обрабатывает полученный ответ о деле.
        1. Восстанавливает стандартный курсор.
        2. Если в ответе есть ошибка, выводит сообщение пользователю.
        3. В противном случае передаёт данные методу show_case_info().
        """
        QApplication.restoreOverrideCursor()
        if "error" in response:
            self.show_error(f"Ошибка получения информации: {response['error']}")
        else:
            self.show_case_info(response)

    def on_case_info_error(self, error_message):
        """Обрабатывает ошибки при получении информации о деле."""
        QApplication.restoreOverrideCursor()
        self.show_error(f"Ошибка получения информации: {error_message}")

    def get_case_info_from_selection(self, row, column):
        """
        Запрашивает информацию о судебном деле, запуская отдельный поток.
        1. Меняет курсор на "ожидание" для обозначения загрузки.
        2. Извлекает номер дела из таблицы.
        3. Формирует JSON-запрос.
        4. Создаёт и запускает поток WorkerThread для выполнения запроса.
        5. Подключает обработчики для успешного и ошибочного завершения потока.
        """
        QTimer.singleShot(100, lambda: QApplication.setOverrideCursor(Qt.BusyCursor))  # Обновление курсора, чтобы программа не говорила что она зависает

        # Получаем номер дела
        self.selected_case_number = self.table.item(row, 0).text()

        # Формируем данные для отправки
        payload = {"CaseNumber": self.selected_case_number}

        # Создаём и запускаем поток
        self.worker = WorkerThread("get_case_info", payload, self.server_url)
        self.worker.finished.connect(self.on_case_info_finished)
        self.worker.error.connect(self.on_case_info_error)
        self.worker.start()


    def show_case_info(self, case_info):
        """
        Этот метод используется для отображения подробной информации о выбранном деле,
        после нажатия на кнопку 'Показать информацию о деле' пользователем.
        """
        parsed_data = parse_case_info(case_info)  # Обрабатываем данные

        # Создаем новое окно для отображения информации
        details_window = QDialog(self)
        details_window.setWindowTitle("Информация о деле")
        details_window.setMinimumSize(800, 500)

        # Создаем текстовое поле для отображения информации
        text_area = QTextEdit(details_window)
        text_area.setReadOnly(True)  # Только для чтения
        text_area.setText(parsed_data)  # Устанавливаем обработанные данные

        # Добавляем кнопку "Открыть прилегающие документы"
        open_docs_button = QPushButton("Открыть прилегающие документы", details_window)
        open_docs_button.clicked.connect(lambda: self.open_case_documents_from_details_window(case_info))

        # Добавляем кнопку "Скачать прилегающие документы"
        download_docs_button = QPushButton("Скачать прилегающие документы", details_window)
        download_docs_button.clicked.connect(lambda: self.download_case_documents_from_details_window(case_info))

        # Добавляем кнопку закрытия
        close_button = QPushButton("Закрыть", details_window)
        close_button.clicked.connect(details_window.close)

        open_docs_button.setWhatsThis("Нажмите, чтобы открыть связанные с делом документы.")
        download_docs_button.setWhatsThis("Нажмите, чтобы скачать все документы по данному делу.")
        close_button.setWhatsThis("Закрывает это окно.")

        # Макет окна
        layout = QVBoxLayout()
        layout.addWidget(text_area)
        layout.addWidget(open_docs_button)
        layout.addWidget(download_docs_button)
        layout.addWidget(close_button)

        details_window.setLayout(layout)
        details_window.exec()

    def open_case_documents_from_details_window(self, case_info):
        links = self.extract_document_links(case_info)
        if not links:
            QMessageBox.information(self, "Документы", "Прилегающие документы не найдены.")
            return

        self.worker = DocumentOperationWorker(self._open_case_documents, links)
        self.worker.finished.connect(lambda: print("Документы открыты"))
        self.worker.error.connect(lambda msg: print(f"Ошибка при открытии документов: {msg}"))
        self.worker.start()

    def _open_case_documents(self, links):
        """
        Открывает прилегающие документы для выбранного судебного дела.
        1. Получает информацию о выбранном деле из таблицы.
        2. Проверяет наличие номера дела.
        3. Выполняет запрос к серверу для получения информации о деле.
        4. Проверяет наличие ошибок в ответе сервера.
        5. Извлекает ссылки на документы и открывает их в браузере.
        6. Обрабатывает возможные ошибки подключения и запроса.
        """

        try:
            # Открываем ссылки
            for link in links:
                QDesktopServices.openUrl(QUrl(link))
        except requests.Timeout:
            QMessageBox.critical(self, "Ошибка", "Ошибка: превышено время ожидания ответа от сервера.")
        except requests.ConnectionError:
            QMessageBox.critical(self, "Ошибка", "Ошибка: невозможно подключиться к серверу.")
        except requests.RequestException as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка запроса: {str(e)}")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Неизвестная ошибка: {str(e)}")

    def get_selected_case(self):
        """
        Возвращает информацию о выбранной строке в таблице судебных дел.
        1. Получает текущую выбранную строку из таблицы.
        2. Извлекает данные из колонок для выбранной строки.
        3. Возвращает данные в виде словаря с информацией о деле.
        """
        selected_items = self.table.selectedItems()
        if not selected_items:
            return None

        # Получаем номер текущей строки
        row = self.table.currentRow()

        # Извлекаем данные из всех колонок в строке
        case = {
            "CaseNumber": self.table.item(row, 0).text() if self.table.item(row, 0) else None,
            "courtName": self.table.item(row, 1).text() if self.table.item(row, 1) else None,
            "judgeName": self.table.item(row, 2).text() if self.table.item(row, 2) else None,
            "date": self.table.item(row, 3).text() if self.table.item(row, 3) else None,
            "participants": self.table.item(row, 4).text() if self.table.item(row, 4) else None
        }

        return case

    # Вспомогательный метод для извлечения ссылок на документы
    def extract_document_links(self, case_info):
        """
        Извлекает все ссылки на документы из информации о деле.
        1. Рекурсивно обрабатывает данные о деле.
        2. Ищет ключи, содержащие ссылки на файлы.
        3. Добавляет ссылки на документы в список.
        4. Возвращает список ссылок на документы.
        """
        links = []

        def search_links(data):
            if isinstance(data, dict):
                for key, value in data.items():
                    if key.lower() == "file" and isinstance(value, str) and value.startswith("http"):
                        links.append(value)
                    elif isinstance(value, (dict, list)):
                        search_links(value)
            elif isinstance(data, list):
                for item in data:
                    search_links(item)

        search_links(case_info)
        return links


    def download_case_documents_from_details_window(self, case_info):
        links = self.extract_document_links(case_info)
        if not links:
            QMessageBox.information(self, "Документы", "Прилегающие документы не найдены.")
            return

        self.worker = DocumentOperationWorker(self._download_case_documents, links)
        self.worker.finished.connect(lambda: print("Документы загружены"))
        self.worker.error.connect(lambda msg: print(f"Ошибка загрузки документов: {msg}"))
        self.worker.start()

    def _download_case_documents(self, links):
        """
        Асинхронно скачивает документы для текущего выбранного дела.
        """

        driver, download_folder = None, None
        try:
            driver, download_folder = setup_browser()
            if driver is None:
                raise Exception("Не удалось запустить браузер для загрузки.")

            download_pdfs(driver, links)

        except Exception as e:
            raise e
        finally:
            if driver:
                driver.quit()
            if download_folder:
                os.startfile(download_folder)

    def extract_filename_from_url(self, url):
        """Извлекает имя файла из URL."""
        parsed_url = urlparse(url)
        return Path(parsed_url.path).name

    def show_full_help(self):
        help_text = """
        Руководство пользователя:

        1. Введите фильтры в соответствующие поля: номер дела, название суда, имя судьи и участников.
        2. Установите диапазон дат с помощью календаря или вручную.
        3. Нажмите "Поиск", чтобы выполнить поиск дел.
        4. Нажмите "Показать информацию о деле", чтобы открыть окно со всей информацией, которая есть о деле. 
        5. В новом окне нажмите "Открыть прилегающие документы", чтобы открыть прилегающие документы в браузере.
        6. В новом окне нажмите "Скачать прилегающие документы", чтобы скачать прилегающие документы.
        """
        QMessageBox.information(self, "Справка", help_text)

    def show_chatgpt_help(self):
        help_text = """
        Справка по вкладке "Спросить ChatGPT":

        - Введите ваш вопрос в текстовое поле.
        - Нажмите "Задать вопрос" для отправки запроса.
        - Ответ от ChatGPT появится ниже.
        - Старайтесь формулировать вопросы чётко, чтобы получить наиболее точный ответ.
        
        Рекомендации по составлению запросов:
        - Уточняйте юридическую суть запроса: например, "оспаривание патента", "признание сделки недействительной", "банкротство должника", "процессуальные нарушения".
        - Используйте конкретные формулировки (Например "Найди судебные решения, связанные с односторонним расторжением договора в связи с пандемией.")
        - Не используйте обобщённые формулировки вроде "всё по теме банкротства" — конкретизируйте проблему. 
        """
        #- ИИ не помнит предыдущие сообщения. Каждый запрос обрабатывается отдельно, без учёта истории переписки, поэтому при необходимости повторяйте важные детали в каждом новом вопросе.
        QMessageBox.information(self, "Справка", help_text)

    def show_error(self, message):
        QMessageBox.critical(self, "Ошибка", message)

if __name__ == "__main__":
    api_key = get_api_key()

    # Если API-ключ есть, пытаемся отправить его на сервер
    if api_key:
        send_key_to_server(api_key)
    else:
        print("API-ключ отсутствует. Поиск невозможен.")

    # Запускаем GUI
    app = qasync.QApplication(sys.argv)
    client = ClientInterface()
    client.show()

    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    try:
        with loop:
            loop.run_forever()
    except KeyboardInterrupt:
        pass
    finally:
        loop.close()
