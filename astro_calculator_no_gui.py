"""Астрокалькулятор: консольная версия (Windows и Linux). Расчёты лежат в astro_core.py"""

import os
import sys

import astro_core as core

os.system("")  # включает цвета ANSI в консоли Windows

# Цвета

RESET = "\033[0m"      # Сброс цвета к стандартному
RED = "\033[31m"        # Красный (для ошибок)
GREEN = "\033[32m"      # Зеленый (для результатов)
YELLOW = "\033[33m"     # Желтый (для Луны)
CYAN = "\033[36m"       # Голубой (для Сатурна и Юпитера)
BOLD = "\033[1m"        # Жирный шрифт
DARK_RED = "\033[38;5;88m"  # Темно-красный / коричневатый (для Марса)
WHITE = "\033[37m"          # Белый (для Венеры)

LEVEL_COLORS = {"ok": GREEN, "warn": YELLOW, "bad": RED, "good": CYAN, "great": GREEN, "mid": YELLOW}
PLANET_COLORS = {"saturn": CYAN, "jupiter": CYAN, "moon": YELLOW, "venus": WHITE, "mars": DARK_RED}


# Быстрый выход по команде exit

def get_input(prompt):
    """Универсальный ввод с возможностью выйти в любой момент"""
    val = input(prompt).strip()
    if val.lower() in ('exit', 'quit'):
        print(f"{YELLOW} Выход из программы...{RESET}")
        sys.exit()
    return val


# Защита в случае написании букв

def get_number(prompt, num_type=float, min_value=None, max_value=None):
    """Ввод чисел с защитой от букв, запятой в дробях и недопустимых значений"""
    while True:
        val = get_input(prompt).replace(",", ".")
        try:
            number = num_type(val)
        except ValueError:
            print(f"{RED}Некорректно, напишите еще раз.{RESET}")
            continue
        if min_value is not None and number < min_value:
            print(f"{RED}Значение должно быть не меньше {min_value}.{RESET}")
            continue
        if max_value is not None and number > max_value:
            print(f"{RED}Значение должно быть не больше {max_value}.{RESET}")
            continue
        return number


def ask_coordinates():
    """Спрашивает координаты. Возвращает (широта, долгота) или None, если пользователь пропустил"""
    print(f"\n{BOLD}--- ВВОД КООРДИНАТ ДЛЯ ОНЛАЙН-ПОГОДЫ ---{RESET}")
    while True:
        lat_input = get_input("Введите широту (например, 43.58) или нажмите '1' для пропуска: ").replace(",", ".")
        if lat_input == '1':
            print(f"{YELLOW}Пропуск погодных условий...{RESET}")
            return None

        lon_input = get_input("Введите долготу (например, 39.72) или нажмите '1' для пропуска: ").replace(",", ".")
        if lon_input == '1':
            print(f"{YELLOW}Пропуск погодных условий...{RESET}")
            return None

        try:
            latitude = float(lat_input)
            longitude = float(lon_input)
        except ValueError:
            print(f"{RED}Неверный формат! Повторите попытку или нажмите 1 для пропуска расчета погодных условий.{RESET}")
            continue

        try:
            core.validate_coordinates(latitude, longitude)
        except ValueError as e:
            print(f"{RED}Ошибка: {e} Повторите ввод.{RESET}")
            continue
        return latitude, longitude


def show_weather(latitude, longitude):
    print(f"{CYAN}[ПОГОДА И АСТРОНОМИЯ]: Отправка запроса к Open-Meteo...{RESET}")
    try:
        w = core.fetch_weather(latitude, longitude)
    except Exception as e:
        print(f"{RED}[ОШИБКА СЕТИ]: Подробности ошибки: {type(e).__name__} -> {e}{RESET}")
        return

    print(f"\n{CYAN}--- АСТРО-СВОДКА ПОГОДЫ И ЭФЕМЕРИД ---{RESET}")
    print(f"{GREEN}📍 Координаты: {latitude}, {longitude}, ~ {w['city']} | Температура: {w['temp']}°C{RESET}")
    print(f"{GREEN}☁️  Облачность на текущий момент: {w['cloud_cover']}%{RESET}")
    print(f"{YELLOW}🌅 Рассвет: {w['sunrise']} | 🌇 Закат: {w['sunset']}{RESET}")
    print(f"{YELLOW}🌙 Фаза Луны: {w['moon_text']}{RESET}")
    print(f"{YELLOW}📈 Восход Луны: {w['moonrise']} | 📉 Заход Луны: {w['moonset']}{RESET}")

    level, text = core.cloud_verdict(w["cloud_cover"])
    print(f"{LEVEL_COLORS[level]}{text}{RESET}")


def show_planets(latitude, longitude):
    print(f"\n{CYAN}--- РАСЧЕТ ПОЛОЖЕНИЯ ПЛАНЕТ (EPHEM) ---{RESET}")
    planets = core.compute_planets(latitude, longitude)
    if planets is None:
        print(f"{YELLOW}Библиотека ephem не установлена. Установите:  pip install ephem{RESET}")
        return

    print(f"{CYAN}(время восхода и захода — по часам вашего компьютера){RESET}")
    for p in planets:
        status = f"{LEVEL_COLORS[p['level']]}{p['status']}{RESET}"
        if p["rise"] is None:
            print(f"{CYAN}{p['name']}:{RESET} не пересекает горизонт в данной точке | Статус: {status}")
        else:
            print(f"{CYAN}{p['name']}:{RESET}")
            print(f"   📈 Восход: {p['rise']} | 📉 Заход: {p['set']} | Статус: {status}")


def show_results(r, user_input, bortle):
    if r["over_limit"]:
        print(f"\n{RED} {BOLD}[⚠️  ПРЕДУПРЕЖДЕНИЕ]: Превышено максимальное полезное увеличение телескопа!{RESET}")
        print(f"{RED}Текущее увеличение: {r['current_mag']}х, а предел вашего телескопа: {r['max_mag']}х.{RESET}")
        print(f"{RED}Изображение будет слишком темным и размытым, сфокусироваться не удастся. \n{RESET}")

    print(f"{GREEN}{r['focal_eff']} mm {RESET} - Итоговое фокусное расстояние телескопа{RESET} ")
    print(f"{GREEN}x {r['current_mag']}{RESET}  - Итоговое увеличение(крат){RESET}")
    print(f"{GREEN}f/ {r['light_ratio']}{RESET} - Светосила трубы{RESET}")
    print(f"{GREEN}{r['exit_pupil']} mm{RESET} - Выходной зрачек{RESET}")
    print(f"{GREEN}{r['true_fov']} ° {RESET} - Поле зрения в окуляре{RESET}")

    # Краткий чек-лист, что можно увидеть
    print(f"\n{BOLD}--- Шпаргалка наблюдателя (Планеты и Луна) ---{RESET}")
    intro, items = r["cheatsheet"]
    if intro:
        print(intro)
    for key, text in items:
        print(f"{PLANET_COLORS[key]}{text}{RESET}")

    # Видно ли будет дип скай
    print(f"\n{GREEN}{BOLD}--- НАБЛЮДЕНИЕ ГЛУБОКОГО КОСМОСА ---{RESET}")
    if r["object_found"]:
        print(f"{GREEN}Выбран объект: {r['obj_name']} ({r['obj_choice']}){RESET}")
        print(f"{GREEN}Поверхностная яркость объекта: {r['sb_object']} mag/arcsec²{RESET}")
        print(f"{GREEN}Яркость фона неба (Бортль {bortle}): {r['sky_brightness']} mag/arcsec²{RESET}")
        print(f"\n{BOLD}Вердикт по видимости объекта:{RESET}")
        level, text = r["verdict"]
        print(f"{LEVEL_COLORS[level]}{text}{RESET}")
        fit_level, fit_percent, fit_text = r["fit"]
        print(f"\n{BOLD}Поле зрения и размер объекта:{RESET}")
        print(f"{LEVEL_COLORS[fit_level]}{fit_text}{RESET}")
        if r["fit_hint_eyepiece"]:
            print(f"{YELLOW}Чтобы объект поместился, попробуйте окуляр около {r['fit_hint_eyepiece']} мм.{RESET}")
    else:
        print(f"{YELLOW}⚠️  Объект «{user_input}» не найден в базе (или в базе нет его яркости/размера).{RESET}")
        print(f"{YELLOW}Данные по планетам и Луне выше от этого не зависят.{RESET}")


def main():
    # Проверка интернета
    is_online = core.check_internet()
    if is_online:
        print(f"{GREEN}{BOLD}[СЕТЬ]: Подключено к сети интернет (Онлайн-режим активен){RESET}")
    else:
        print(f"{RED}{BOLD}[СЕТЬ]: Нет подключения к сети (Автономный режим){RESET}")
        if core.requests is None:
            print(f"{YELLOW}Подсказка: установите библиотеку командой  pip install requests{RESET}")

    # Загружаем базу данных
    try:
        base = core.load_astro_base()
        print(f"{GREEN}{BOLD}[БАЗА ДАННЫХ]: Успешно загружено объектов из OpenNGC: {len(base)}{RESET}")
    except FileNotFoundError as e:
        base = {}
        print(f"{RED}{BOLD}[ОШИБКА БАЗЫ]: {e}!{RESET}")

    # Координаты, погода и планеты
    coords = None
    if not is_online:
        print(f"\n{YELLOW}📍 Нет интернета: погода и положение планет пропущены.{RESET}")
    else:
        coords = ask_coordinates()

    if coords is not None:
        show_weather(*coords)
        show_planets(*coords)
    else:
        print(f"{YELLOW}📍 Погодные условия пропущены.{RESET}")

    # Информация о телескопе
    while True:
        aperture = get_number("Введите апертуру телескопа (в мм): ", float, min_value=1)
        focal_scope = get_number("Введите фокусное расстояние телескопа (в мм): ", float, min_value=1)
        focal_eyepiece = get_number("Введите фокусное расстояние окуляра (в мм): ", float, min_value=1)
        afov = get_number("Введите AFOV (если не знаете, или у вас бюджетный окуляр, вводите - 52): ", float, min_value=1)
        barlow = get_number("Введите кратность Барлоу/Редуктора (если нет, введите 1): ", float, min_value=0.1)
        bortle = get_number("Введите уровень засветки по шкале Бортля (от 1 до 9): ", int, min_value=1, max_value=9)
        user_input = get_input("Введите номер объекта NGC (например, NGC0224, NGC1976) если нет, введите любое число: ").strip().upper()

        try:
            result = core.calculate_telescope(aperture, focal_scope, focal_eyepiece, afov, barlow,
                                              bortle, core.normalize_object_id(user_input), base)
        except ValueError as e:
            print(f"{RED}{BOLD}[ОШИБКА]: {e}{RESET}")
            continue

        show_results(result, user_input, bortle)

        # В самом конце цикла предлагаем пользователю выбор
        print("\n-------------------------------------------")
        choice = get_input("Чтобы посчитать еще раз, нажмите 1. Чтобы выйти, нажмите 9: ")

        if choice == "9":
            print("Спасибо за использование калькулятора! Чистого неба! 🔭")
            break
        elif choice == "1":
            print("\nЗапуск нового расчета...")
        else:
            print("\nНеверный ввод. Возврат к началу расчетов...")


if __name__ == "__main__":
    main()
