from concurrent.futures import ThreadPoolExecutor, as_completed
import logging

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def parse_case_info(data):
    """Обработка python-словаря с информацией о деле"""
    try:
        result = []

        # Обрабатываем CaseInfo
        case_info = data.get("Result", {}).get("CaseInfo", {})
        if case_info:
            result.append("Информация о деле:")
            result.append(f"  Дата начала: {case_info.get('StartDate') or 'Не указано'}")
            result.append(f"  Статус: {case_info.get('State') or 'Не указано'}")
            result.append(f"  Тип: {case_info.get('typeTitle') or 'Не указано'}")
            result.append("")

        # Обрабатываем участников (Participants)
        participants = data.get("Result", {}).get("Participants", {})
        if isinstance(participants, dict):
            role_mapping = {
                "Plaintiffs": "Истцы",
                "Respondents": "Ответчики",
                "Thirds": "Третьи лица",
                "Others": "Прочие участники"
            }
            participants_result = []

            for role, items in participants.items():
                if isinstance(items, list) and items:
                    role_name = role_mapping.get(role, role)
                    section = [f"  {role_name}:"]
                    for item in items:
                        section.append(f"    Имя: {item.get('Name') or 'Не указано'}")
                        section.append(f"    Адрес: {item.get('Address') or 'Не указано'}")
                        section.append(f"    ИНН: {item.get('INN') or 'Не указано'}")
                        section.append("")
                    participants_result.append("\n".join(section))

            if participants_result:
                result.append("Участники:")
                result.extend(participants_result)

        # Обрабатываем CaseInstances
        case_instances = data.get("Result", {}).get("CaseInstances", [])
        if isinstance(case_instances, list) and case_instances:
            result.append("Этапы рассмотрения дела:")
            for instance in case_instances:
                court = instance.get("Court", {})
                result.append(f"  Суд: {court.get('Name') or 'Не указано'} ({court.get('Url') or 'Нет URL'})")
                result.append(f"  Уровень: {instance.get('InstanceLevel') or 'Не указано'}")

                # Судьи
                judges = instance.get("Judges", [])
                if judges:
                    result.append(f"  Судьи: {', '.join(judge.get('Name') or 'Не указано' for judge in judges)}")
                else:
                    result.append("  Судьи: Не указаны")

                # События
                events = instance.get("InstanceEvents", [])
                if events:
                    result.append("  События:")
                    for event in events:
                        result.append(f"    Тип события: {event.get('EventTypeName') or 'Не указано'}")
                        result.append(f"    Дата: {event.get('Date') or 'Не указано'}")
                        result.append(f"    Доп. информация: {event.get('AdditionalInfo') or 'Не указано'}")
                        result.append(f"    Сумма иска: {event.get('ClaimSum') or 'Не указано'}")
                        result.append("")
                        # Поле "Файл" скрыто, но остаётся в данных
                        _hidden_file = event.get('File') or 'Нет файла'
                else:
                    result.append("  События: Не указаны")
                result.append("")

        return "\n".join(result)
    except Exception as e:
        logging.exception(f"Ошибка при обработке дела: {str(e)}")
        return f"Ошибка обработки данных: {str(e)}"


def parse_multiple_cases_concurrently(data_list):
    """
    Параллельная обработка списка дел.
    :param data_list: список словарей с данными о делах
    :return: список результатов обработки
    """
    results = []
    with ThreadPoolExecutor(max_workers=5) as executor:  # Используем до 5 потоков
        future_to_data = {executor.submit(parse_case_info, data): data for data in data_list}

        for future in as_completed(future_to_data):
            try:
                results.append(future.result())
            except Exception as e:
                logging.error(f"Ошибка при параллельной обработке: {e}")
                results.append(f"Ошибка при обработке: {str(e)}")

    return results
