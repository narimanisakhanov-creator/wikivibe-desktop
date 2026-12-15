"""Linux UI messages. Use English source strings and interpolate only after lookup."""

import os
import re


def system_language():
    # Match the desktop's ordered LANGUAGE preferences, then POSIX message locale.
    locales = (os.getenv("LANGUAGE") or os.getenv("LC_ALL") or os.getenv("LC_MESSAGES")
               or os.getenv("LANG") or "C")
    for locale in locales.split(":"):
        language = re.split(r"[-_.@]", locale.strip().lower(), maxsplit=1)[0]
        if language == "ru":
            return "ru"
        if language in ("en", "c", "posix"):
            break
    return "en"


_RU = {
    "Open WikiVibe account": "Открыть аккаунт WikiVibe",
    "Account": "Аккаунт",
    "Refresh account": "Обновить данные аккаунта",
    "Quit WikiVibe": "Закрыть WikiVibe",
    "Signed out": "Вы не вошли",
    "Sign in": "Войти",
    "Sign out": "Выйти",
    "Cancel": "Отмена",
    "Balance unavailable": "Баланс недоступен",
    "Unavailable": "Недоступно",
    "Session not verified": "Сессия не подтверждена",
    "Balance: {amount}": "Баланс: {amount}",
    "Bonus: {amount}": "Бонусы: {amount}",
    "Frozen: {amount}": "Заморожено: {amount}",
    "Restoring session...": "Восстанавливаем сессию…",
    "Refreshing account...": "Обновляем данные аккаунта…",
    "Signing out...": "Выходим из аккаунта…",
    "Waiting for browser sign-in...": "Ждём входа через браузер…",
    "Saving session...": "Сохраняем сессию…",
    "Sign-in cancelled.": "Вход отменён.",
    "Could not open the default browser.": "Не удалось открыть браузер по умолчанию.",
    "WikiVibe could not complete the operation.": "Не удалось завершить операцию в WikiVibe.",

    "API key": "API-ключ",
    "Gateway": "Шлюз",
    "Load keys": "Загрузить ключи",
    "Loading API keys...": "Загружаем API-ключи…",
    "Personal": "Личный",
    "Team": "Командный",
    "Key {id}": "Ключ {id}",
    "[redacted]": "[скрыто]",
    "Personal keys: {error}": "Личные ключи: {error}",
    "Team keys: {error}": "Командные ключи: {error}",
    "No usable API keys on this account.": "В этом аккаунте нет доступных API-ключей.",
    "The previous key is unavailable. Select another key.": "Прежний ключ недоступен. Выберите другой ключ.",
    "This session cannot access these API keys. You are still signed in.":
        "У этой сессии нет доступа к этим API-ключам. Вы по-прежнему в системе.",
    "The gateway refused this API key. Choose another key or gateway.":
        "Шлюз отклонил API-ключ. Выберите другой ключ или шлюз.",
    "This key does not support: {agents}.": "Этот ключ несовместим с агентами: {agents}.",
    "Available models": "Доступные модели",
    "Load models": "Загрузить модели",
    "Loading models...": "Загружаем модели…",
    "Preview setup": "Проверить настройку",
    "Preview restore": "Проверить откат",
    "Checking agent configurations...": "Проверяем настройки агентов…",
    "Review configuration changes": "Просмотр изменений",
    "Agent": "Агент",
    "Added": "Добавлено",
    "Removed": "Удалено",
    "Changed": "Изменено",
    "Missing selections": "Недоступные выбранные модели",
    "This file may contain an API key after the change.": "После изменения файл может содержать API-ключ.",
    "Restore": "Восстановить",
    "Apply": "Применить",
    "No changes to apply.": "Нет изменений.",
    "Updating agent configurations...": "Обновляем настройки агентов…",
    "Configuration files updated: {count}.": "Обновлено файлов конфигурации: {count}.",

    "WikiVibe returned an unreadable response.": "Не удалось прочитать ответ WikiVibe.",
    "The WikiVibe session has expired.": "Срок действия сессии WikiVibe истёк.",
    "WikiVibe rejected the request (HTTP {code}).": "WikiVibe отклонил запрос (HTTP {code}).",
    "Could not reach WikiVibe.": "Не удалось подключиться к WikiVibe.",
    "WikiVibe did not accept the request.": "WikiVibe отклонил запрос.",
    "WikiVibe did not report a valid balance.": "WikiVibe вернул некорректный баланс.",
    "Unknown WikiVibe gateway.": "Неизвестный шлюз WikiVibe.",
    "No available models for this key.": "Для этого ключа нет доступных моделей.",
    "WikiVibe received the sign-in response. Return to the desktop app.":
        "WikiVibe получил ответ на запрос входа. Вернитесь в приложение.",
    "This is not the expected WikiVibe sign-in response.": "Неожиданный ответ на запрос входа в WikiVibe.",
    "Could not open the local sign-in listener.": "Не удалось запустить локальный сервер для входа.",
    "The browser sign-in expired.": "Время ожидания входа через браузер истекло.",
    "Browser sign-in was declined.": "Вход через браузер отклонён.",
    "The bundled agent setup could not run.": "Не удалось запустить встроенную настройку агентов.",
    "The bundled Node.js is not compatible.": "Встроенная версия Node.js несовместима с системой.",
    "No compatible models for this agent.": "Для этого агента нет совместимых моделей.",
    "The configuration changed. Review a new preview.": "Настройки изменились. Проверьте изменения ещё раз.",
    "Another configuration operation is in progress.": "Уже выполняется другая операция с настройками.",
    "The existing configuration could not be read.": "Не удалось прочитать текущие настройки.",
    "The existing configuration path is unsafe.": "Путь к текущим настройкам небезопасен.",
    "Agent setup failed.": "Не удалось настроить агента.",

    "WikiVibe desktop session": "Сессия настольного приложения WikiVibe",
    "Could not read the system keyring.": "Не удалось прочитать системное хранилище ключей.",
    "The saved session was unreadable. Sign in again.": "Не удалось прочитать сохранённую сессию. Войдите снова.",
    "Could not save the session in the system keyring.": "Не удалось сохранить сессию в системном хранилище ключей.",
    "Could not delete the session from the system keyring.": "Не удалось удалить сессию из системного хранилища ключей.",
    "Could not reactivate saved sign-in. Check the WikiVibe settings directory.":
        "Не удалось снова включить автоматический вход. Проверьте каталог настроек WikiVibe.",
    "Could not remove the saved session or block automatic sign-in. Check the keyring before restarting.":
        "Не удалось удалить сессию или отключить автоматический вход. Перед перезапуском проверьте хранилище ключей.",
    "Automatic sign-in is blocked. Unlock the system keyring and restart to retry deletion.":
        "Автоматический вход отключён. Разблокируйте хранилище ключей и перезапустите приложение, чтобы повторить удаление.",
    "Check the WikiVibe settings directory before signing in again.":
        "Перед повторным входом проверьте каталог настроек WikiVibe.",
    "Sign in to WikiVibe first.": "Сначала войдите в WikiVibe.",
    "The WikiVibe balance could not be read.": "Не удалось получить баланс WikiVibe.",
}

_RU.update({
    'Black': 'Чёрная', 'Gray': 'Серая', 'White': 'Белая', 'Theme': 'Тема',
    'Statistics': 'Статистика', 'Appearance': 'Внешний вид', 'Model speed': 'Скорость моделей',
    'Expenses': 'Расходы', 'Requests': 'Запросы', 'Tokens': 'Токены',
    'Balance forecast': 'На сколько хватит баланса', 'Daily expenses': 'Расходы по дням',
    'By model': 'По моделям', 'Today': 'Сегодня', '7 days': '7 дней', '30 days': '30 дней',
    'Custom dates': 'Свой период', 'From': 'С', 'To': 'По', 'Show report': 'Показать отчёт',
    'All keys': 'Все ключи', 'Compact widget': 'Компактный виджет', 'Report cards': 'Карточки отчёта',
    'Maximum columns': 'Максимум колонок', 'Could not save settings.': 'Не удалось сохранить настройки.',
    'Select a period and show the report.': 'Выберите период и нажмите «Показать отчёт».',
    'Use YYYY-MM-DD, up to 366 days through today.': 'Введите даты ГГГГ-ММ-ДД, не более 366 дней до сегодняшнего дня включительно.',
    'Loading report…': 'Загружаем отчёт…', '{days} days': '{days} дн.',
    ' · Forecast is account-wide': ' · Прогноз по всему аккаунту',
})
_RU.update({
    "The start date must not be after the end date.": "Начальная дата не может быть позже конечной.",
    "The WikiVibe session changed. Refresh the report.": "Сессия WikiVibe изменилась. Обновите отчёт.",
    "Show public model speed on hover": "Скорость моделей при наведении",
    "Refresh catalog": "Обновить каталог",
    "24-hour gateway averages, not your requests. Speed includes the wait for the first token (TTFT). Only selected models are checked every 5 minutes. No API key is used.": "Средние показатели шлюза за 24 часа, а не ваших запросов. Скорость учитывает время ожидания первого токена (TTFT). Раз в 5 минут проверяются только выбранные модели. API-ключ не используется.",
    "Public model": "Модель из публичного каталога",
    "Model speed": "Скорость модели",
    "Could not save model speed settings. Changes apply only until restart.": "Не удалось сохранить настройки скорости моделей. Изменения действуют только до перезапуска.",
    "Could not load the public model catalog.": "Не удалось загрузить публичный каталог моделей.",
    "Updating model speed…": "Обновляем показатели скорости…",
    "The public model catalog is empty.": "Публичный каталог моделей пуст.",
    "Select models to show in the widget tooltip.": "Выберите модели для показа в подсказке виджета.",
    "Not in catalog · uncheck to remove": "Нет в каталоге · снимите отметку, чтобы удалить",
    "Update failed": "Ошибка обновления",
    "Loading…": "Загружаем…",
    "Stale": "Данные устарели",
    "No samples": "Нет замеров",
    "{tps} tok/s · TTFT {seconds} s": "{tps} ток/с · TTFT {seconds} с",
    "Updates": "Обновления",
    "Installed version unavailable.": "Не удалось определить установленную версию.",
    "Installed: {version}": "Установлена версия {version}",
    "View release on GitHub": "Открыть выпуск на GitHub",
    "Check for updates": "Проверить обновления",
    "Could not check for updates. Try again later.": "Не удалось проверить обновления. Попробуйте позже.",
    "No Linux releases found.": "Выпусков для Linux пока нет.",
    "WikiVibe is up to date.": "Установлена актуальная версия WikiVibe.",
    "WikiVibe {version} is available for Linux.": "Доступна версия WikiVibe {version} для Linux.",
    "Checking for updates...": "Проверяем обновления…"
})
_MESSAGES = _RU if system_language() == "ru" else {}


def tr(source, **values):
    message = _MESSAGES.get(source, source)
    return message.format(**values) if values else message
