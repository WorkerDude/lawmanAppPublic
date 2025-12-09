from cryptography.fernet import Fernet
from flask import Flask, request, jsonify
from arbitr import search_cases_concurrently, get_case_info
from handle_chatgpt import *
import logging
from requests import RequestException
from traceback import format_exc

import json
from openai import OpenAI


SECRET_KEY = b"Anao87NdX1TQaggpA601u3tCYUn78sAkMY4UYoRQW2s="
fernet = Fernet(SECRET_KEY)

# Создание экземпляра Flask-приложения
app = Flask(__name__)

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

# Глобальная переменная для хранения ключей для API
api_key = None
gpt_key = None

# Сессия OpenAI
client = None

@app.route('/', methods=['POST'])
def receive_key():
    """
    Получение API-ключа от клиента и сохранение в глобальной переменной.
    """
    global api_key, gpt_key, client
    data = request.json

    try:
        encrypted_api_key = data.get('api_key')
        encrypted_gpt_key = data.get('gpt_key')

        api_key = fernet.decrypt(encrypted_api_key.encode()).decode() if encrypted_api_key else None
        gpt_key = fernet.decrypt(encrypted_gpt_key.encode()).decode() if encrypted_gpt_key else None

        if gpt_key:
            client = OpenAI(api_key=gpt_key)

        return jsonify({"message": "API ключи были получены."})
    except Exception as e:
        return jsonify({"error": f"Ошибка при расшифровке: {str(e)}"}), 400

@app.route('/search_cases', methods=['POST'])
def search_cases_route():
    """
    Обработчик поиска дел. Получает параметры запроса от клиента,
    выполняет параллельный поиск по номерам дел и возвращает результаты.
    """
    logging.info(f"Полученные данные от клиента: {request.json}")
    global api_key
    if not api_key:
        return jsonify({"error": "API key is not set"}), 400

    data = request.json
    CaseNumber = data.get('CaseNumber')
    courts = data.get('courts')
    participant = data.get('participant')
    startDate = data.get('startDate')
    finishDate = data.get('finishDate')
    page = data.get('page', 1)

    try:
        # Выполнение параллельного поиска дел
        results = search_cases_concurrently(
            api_key,
            cases=[CaseNumber],
            courts=courts,
            participant=participant,
            startDate=startDate,
            finishDate=finishDate,
            page=page
        )
        return jsonify({"results": results})
    except KeyError as e:
        logging.error(f"Отсутствует ключ в JSON: {str(e)}")
        return jsonify({"error": f"Отсутствует ключ в данных: {str(e)}"}), 400
    except ValueError as e:
        logging.warning(f"Ошибка валидации данных: {str(e)}")
        return jsonify({"error": str(e)}), 400
    except RequestException as e:
        logging.error(f"Ошибка запроса к API: {str(e)}")
        return jsonify({"error": "Ошибка связи с API"}), 502
    except Exception as e:
        logging.critical(f"Непредвиденная ошибка: {str(e)}")
        logging.debug(format_exc())  # Вывод полного стека ошибки
        return jsonify({"error": f"Серверная ошибка: {str(e)}"}), 500

@app.route('/get_case_info', methods=['POST'])
def get_case_info_route():
    """
    Получение информации о конкретном деле по номеру.
    """
    global api_key
    if not api_key:
        return jsonify({"error": "API key is not set"}), 400

    data = request.json
    try:
        # Запрос информации о деле
        result = get_case_info(
            api_key=api_key,
            CaseNumber=data.get('CaseNumber'),
        )
        print(result)
        return jsonify(result)
    except KeyError as e:
        logging.error(f"Ошибка доступа к данным: отсутствует ключ {str(e)}")
        return jsonify({"error": f"Отсутствует ключ в данных: {str(e)}"}), 400
    except ValueError as e:
        logging.warning(f"Ошибка валидации данных: {str(e)}")
        return jsonify({"error": str(e)}), 400
    except RequestException as e:
        logging.error(f"Ошибка запроса к API: {str(e)}")
        return jsonify({"error": "Ошибка связи с API"}), 502
    except Exception as e:
        logging.critical(f"Непредвиденная ошибка: {str(e)}")
        logging.debug(format_exc())  # Вывод полного стека ошибки
        return jsonify({"error": f"Серверная ошибка: {str(e)}"}), 500


@app.route('/ask_gpt', methods=['POST'])
def ask_chatgpt():
    """
    Запрос к OpenAI для изменения фильтров и анализа списка дел.
    """
    global gpt_key, client
    if not gpt_key or not client:
        logging.error("GPT key is not set")
        return jsonify({"error": "GPT key is not set"}), 400

    data = request.json
    user_query = data.get("user_query", "")
    thread_id = data.get("thread_id", None)  # Получаем thread_id, если он передан клиентом
    logging.info(f"Получен запрос от клиента: {user_query}, Thread ID: {thread_id}")

    try:
        # Формируем запрос
        prompt = f"""Я хочу чтобы ты вывел ВСЕ номера дел, которые есть по данному вопросу: {user_query}"""

        if thread_id is None:
            # Если thread_id не передан, создаем новый поток
            thread_id = create_new_thread(client)
            logging.info(f"Создан новый поток с ID: {thread_id}")

        # Отправляем сообщение в существующий поток
        openai_response = ask_openai_with_existing_thread(client, thread_id, prompt)

        if openai_response == "Пожалуйста, пользуйтесь программой только для работы в юридическом поле деятельности.":
            return jsonify({"response": openai_response, "thread_id": thread_id})

        logging.info(f"Ответ от ассистента (анализ): {openai_response}")
        return jsonify({"response": openai_response, "thread_id": thread_id})

    except Exception as e:
        error_message = str(e)
        logging.error(f"Ошибка в /ask_gpt: {error_message}")

        if "unsupported_country_region_territory" in error_message:
            response = {"error": "VPN не включен на сервере, сообщите тех. поддержке"}
            return json.dumps(response, ensure_ascii=False), 403, {"Content-Type": "application/json; charset=utf-8"}

if __name__ == '__main__':
    # Запуск Flask-сервера с поддержкой многопоточности
    app.run(host='0.0.0.0', port=5001, threaded=True)
