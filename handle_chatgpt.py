import logging
from time import sleep
from re import match


def create_new_thread(client):
    logging.info("Создание нового потока для общения.")
    thread = client.beta.threads.create()
    logging.info(f"Поток создан с ID {thread.id}")
    return thread.id


def ask_openai_with_existing_thread(client, thread_id, user_prompt):
    logging.info(f"Использование существующего потока с ID {thread_id} для запроса.")
    assistant_id = "asst_y9m9AyTJ8hzi1xUTuiVm4g1C"

    client.beta.threads.messages.create(
        thread_id=thread_id,
        role="user",
        content=user_prompt
    )
    logging.info(f"Сообщение пользователя отправлено в поток {thread_id}")

    run = client.beta.threads.runs.create(
        thread_id=thread_id,
        assistant_id=assistant_id,
    )

    while run.status != "completed":
        sleep(1)
        run = client.beta.threads.runs.retrieve(thread_id=thread_id, run_id=run.id)
        logging.info(f"Статус выполнения: {run.status}")
        if run.status == "failed":
            logging.error(f"Ошибка выполнения ассистента: {run.error}")
            return "Ошибка выполнения ассистента."

    logging.info("Получаем ответ от ассистента...")
    messages = client.beta.threads.messages.list(thread_id=thread_id)

    message = messages.data[0]
    logging.info(f"Ответ от OpenAI: {message}")

    file_id_to_name = {}

    # Собираем отображение file_id -> file_name
    for annotation in message.content[0].text.annotations:
        if annotation.type == "file_citation":
            file_id = annotation.file_citation.file_id
            try:
                file_obj = client.files.retrieve(file_id)
                file_id_to_name[file_id] = file_obj.filename
            except Exception as e:
                logging.warning(f"Не удалось получить имя файла {file_id}: {e}")
                file_id_to_name[file_id] = "[Неизвестный файл]"

    # Заменяем источники на имена файлов
    response_text = message.content[0].text.value
    for annotation in message.content[0].text.annotations:
        if annotation.type == "file_citation":
            file_id = annotation.file_citation.file_id
            filename = file_id_to_name.get(file_id, "неизвестный_файл")

            # Извлекаем номер дела из имени файла (например, A75-14597/2022 из A75-14597-2022_...)
            match_obj = match(r'([А-ЯA-Z0-9]+-\d+)-(\d{4})', filename)
            if match_obj:
                formatted_case_number = f"{match_obj.group(1)}/{match_obj.group(2)}"
            else:
                formatted_case_number = filename  # fallback

            marker = annotation.text  # например:
            response_text = response_text.replace(marker, f" (из дела: {formatted_case_number})")

    logging.info(f"Обновлённый текст с именами файлов: {response_text}")
    return response_text
