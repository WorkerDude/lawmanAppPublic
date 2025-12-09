from urllib.parse import urlencode
import time
import logging
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

def get_response(api_url, params, retries=3, delay=15):
    """
    Выполняет HTTP-запрос к API с обработкой ошибок и повторными попытками при временных сбоях.

    : api_url: URL к API
    : params: Словарь параметров запроса
    : retries: Количество повторных попыток в случае ошибки
    : delay: Задержка между попытками (в секундах)
    :return: JSON-ответ от сервера или сообщение об ошибке
    """
    filtered_params = {key: value for key, value in params.items() if value is not None and value != ""}
    query_string = urlencode(filtered_params)
    full_url = f"{api_url}?{query_string}"
    print(f"HTTP-запрос: {full_url}")

    for attempt in range(retries):
        try:
            response = requests.get(full_url, timeout=120)
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 503:
                print(f"Попытка {attempt + 1}: Сервер временно недоступен. Повтор через {delay} секунд.")
                time.sleep(delay)
            else:
                return {"error": f"HTTP {response.status_code}", "message": response.text}
        except requests.exceptions.RequestException as e:
            print(f"Попытка {attempt + 1}: Ошибка соединения: {str(e)}. Повтор через {delay} секунд.")
            time.sleep(delay)
    return {"error": "Превышено количество попыток подключения."}


def search_cases(api_key, CaseNumber=None, courts=None, participant=None, startDate=None, finishDate=None, page=1):
    """
    Выполняет поиск судебных дел по указанным параметрам.
    : api_key: Ключ API
    : CaseNumber: Номер дела (опционально)
    : courts: Фильтр по судам (опционально)
    : participant: Фильтр по участникам дела (опционально)
    : startDate: Дата начала периода поиска (опционально)
    : finishDate: Дата окончания периода поиска (опционально)
    : page: Номер страницы результатов (по умолчанию 1)
    :return: JSON-ответ с результатами поиска
    """
    API_URL = "https://api-cloud.ru/api/kad_arbitr.php"
    params = {
        "type": "search",
        "token": api_key,
        "CaseNumber": CaseNumber,
        "courts": courts,
        "participant": participant,
        "startDate": startDate,
        "finishDate": finishDate,
        "page": page
    }
    return get_response(API_URL, params)


def search_cases_concurrently(api_key, cases, courts=None, participant=None, startDate=None, finishDate=None, page=1):
    """
    Параллельный поиск дел по списку номеров с поддержкой дополнительных параметров.

    : api_key: Ключ API
    : cases: Список номеров дел
    : courts: Фильтр по судам (опционально)
    : participant: Фильтр по участникам дела (опционально)
    : startDate: Дата начала периода поиска (опционально)
    : finishDate: Дата окончания периода поиска (опционально)
    : page: Номер страницы результатов (по умолчанию 1)
    :return: Список JSON-ответов по каждому делу
    """
    with ThreadPoolExecutor(max_workers=5) as executor:  # 5 потоков
        future_to_case = {
            executor.submit(
                search_cases,
                api_key,
                CaseNumber=case,
                courts=courts,
                participant=participant,
                startDate=startDate,
                finishDate=finishDate,
                page=page
            ): case
            for case in cases
        }
        results = []

        for future in as_completed(future_to_case):
            case = future_to_case[future]
            try:
                data = future.result()
                if isinstance(data, dict) and "error" in data:
                    data["CaseNumber"] = case  # Добавляем номер дела в ответ
                results.append(data)
            except requests.exceptions.RequestException as e:
                results.append({"CaseNumber": case, "error": f"Ошибка запроса: {str(e)}"})
                logging.error(f"Ошибка запроса при обработке дела {case}: {str(e)}")
            except ValueError as e:
                results.append({"CaseNumber": case, "error": f"Ошибка данных: {str(e)}"})
                logging.warning(f"Ошибка данных при обработке дела {case}: {str(e)}")
            except Exception as e:
                results.append({"CaseNumber": case, "error": f"Неизвестная ошибка: {str(e)}"})
                logging.critical(f"Неизвестная ошибка при обработке дела {case}: {str(e)}")

        return results

def get_case_info(api_key, CaseNumber=None):
    """
    Получает информацию о конкретном судебном деле.
    : api_key: Ключ API
    : CaseNumber: Номер дела (обязателен)
    :return: JSON-ответ с информацией о деле или сообщение об ошибке
    """
    API_URL = "https://api-cloud.ru/api/kad_arbitr.php"
    params = {"type": "caseInfo", "token": api_key}
    if CaseNumber:
        params["CaseNumber"] = CaseNumber
    else:
        return {"error": "Either CaseNumber or CaseId must be provided"}

    return get_response(API_URL, params)
