"""
Ядро астрокалькулятора: все расчёты и работа с данными.

Здесь нет input() и print(): функции получают данные и возвращают результат.
Благодаря этому одни и те же формулы использует и консольная версия,
и версия с окном. Править формулы нужно только в этом файле.
"""

import csv
import math
import os
import sys

try:
    import requests
except ImportError:
    requests = None      # без requests работаем офлайн

try:
    import ephem
except ImportError:
    ephem = None         # без ephem не считаем положение планет

# Типы объектов OpenNGC, для которых действует поправка поверхностной яркости
# (галактики и туманности)
EXTENDED_TYPES = {"G", "GPAIR", "GTRPL", "GGROUP", "NEB", "HII", "RFN", "EMN", "SNR", "PN", "CL+N"}
GALAXY_TYPES = {"G", "GPAIR", "GTRPL", "GGROUP"}
NEBULA_TYPES = {"NEB", "HII", "RFN", "EMN", "SNR", "PN", "CL+N"}


def object_kind(obj_type):
    """Вид объекта по типу из каталога: 'galaxy', 'nebula' или 'star' (скопления, звёзды и т.п.)"""
    if obj_type in GALAXY_TYPES:
        return "galaxy"
    if obj_type in NEBULA_TYPES:
        return "nebula"
    return "star"


# ---------- Файлы и база данных ----------

def resource_path(file_name):
    """Путь к файлу рядом с программой (работает и после упаковки в .exe через PyInstaller)"""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, file_name)


def load_astro_base(file_name="ngc.csv"):
    """Загружает каталог. Если файла нет, бросает FileNotFoundError с путём в тексте."""
    path = resource_path(file_name)
    loaded_base = {}
    try:
        file = open(path, mode="r", encoding="utf-8-sig")
    except FileNotFoundError:
        raise FileNotFoundError(f"Файл {file_name} не найден рядом с программой ({path})")

    with file:
        reader = csv.DictReader(file, delimiter=";")
        for row in reader:
            try:
                obj_id = row["Name"].strip().upper()
                mag_str = (row["V-Mag"] or row["B-Mag"] or "").strip().replace(",", ".")
                size_str = (row["MajAx"] or "").strip().replace(",", ".")
                minor_str = (row["MinAx"] or "").strip().replace(",", ".")
                if not (mag_str and size_str):
                    continue

                mag = float(mag_str)
                size = float(size_str)
                if size <= 0:      # нулевой размер ломает логарифм
                    continue
                try:
                    minor = float(minor_str)
                except ValueError:
                    minor = 0.0
                if minor <= 0 or minor > size:   # нет малой оси в каталоге — считаем объект круглым
                    minor = size

                common_name = (row["Common names"] or "").strip()
                if not common_name:
                    common_name = f"Объект NGC (Тип: {row['Type']})"

                loaded_base[obj_id] = {
                    "name": common_name,
                    "mag": mag,
                    "size": size,
                    "minor": minor,
                    "type": (row["Type"] or "").strip().upper(),
                }
            except (ValueError, KeyError, TypeError):
                continue           # битую строку просто пропускаем
    return loaded_base


def normalize_object_id(user_input):
    """NGC224 -> NGC0224. Всё остальное просто приводится к верхнему регистру."""
    user_input = user_input.strip().upper()
    if user_input.startswith("NGC"):
        number_part = user_input.replace("NGC", "").strip()
        return "NGC" + number_part.zfill(4)
    return user_input


# ---------- Интернет, погода, планеты ----------

def check_internet():
    """Проверка наличия интернета"""
    if requests is None:
        return False
    try:
        response = requests.get("https://api.ipify.org", timeout=3)
        return response.status_code == 200
    except requests.RequestException:
        return False


def validate_coordinates(latitude, longitude):
    """Бросает ValueError, если координаты вне допустимых пределов"""
    if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
        raise ValueError("Широта должна быть от -90 до 90, а долгота от -180 до 180!")


def extract_time(iso_string):
    """Из строки вида 2026-06-06T04:30 достаёт только время"""
    if iso_string and "T" in iso_string:
        return iso_string.split("T")[1]
    return "Нет данных"


def first_of(daily, key):
    """Первое значение из списка daily[key] или None"""
    try:
        return daily[key][0]
    except (KeyError, IndexError, TypeError):
        return None


def moon_phase_text(value):
    if value is None:
        return "Нет данных"
    if value < 0.03 or value > 0.97:
        return "🌑 Новолуние (Луну не видно)"
    elif value < 0.22:
        return "🌒 Молодой месяц (растущий серп)"
    elif value < 0.28:
        return "🌓 Первая четверть"
    elif value < 0.47:
        return "🌔 Растущая Луна"
    elif value < 0.53:
        return "🌕 Полнолуние"
    elif value < 0.72:
        return "🌖 Убывающая Луна"
    elif value < 0.78:
        return "🌗 Последняя четверть"
    return "🌘 Старый месяц (убывающий серп)"


def cloud_verdict(cloud_cover):
    """Возвращает (уровень, текст). Уровни: ok / warn / bad"""
    if cloud_cover < 20:
        return "ok", "✨ Видимость объектов: Отличная (небо чистое)."
    elif cloud_cover < 60:
        return "warn", "⚠️ Видимость объектов: Умеренная (переменная облачность)."
    return "bad", "❌ Видимость объектов: Плохая (сплошная облачность)."


def fetch_weather(latitude, longitude):
    """
    Запрашивает погоду и данные о Солнце и Луне (Open-Meteo).
    Возвращает словарь. При ошибке бросает исключение (RuntimeError или ошибку requests).
    """
    if requests is None:
        raise RuntimeError("Не установлена библиотека requests (pip install requests)")

    base_url = (f"https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
                f"&current=temperature_2m,cloud_cover&timezone=auto")
    # Сначала просим всё, включая Луну. Если сервер вернёт ошибку,
    # повторяем без данных о Луне, чтобы погода всё равно показалась.
    response = requests.get(base_url + "&daily=sunrise,sunset,moonrise,moonset,moon_phase", timeout=8)
    if response.status_code != 200:
        response = requests.get(base_url + "&daily=sunrise,sunset", timeout=8)
    if response.status_code != 200:
        raise RuntimeError(f"Сервер погоды вернул код ошибки {response.status_code}")

    weather_data = response.json()
    cloud_cover = weather_data["current"]["cloud_cover"]
    temp = weather_data["current"]["temperature_2m"]

    # Название места: отдельный запрос. Если он упадёт, погода всё равно покажется
    city_name = "Местность"
    try:
        geo_url = (f"https://nominatim.openstreetmap.org/reverse?format=json&lat={latitude}"
                   f"&lon={longitude}&zoom=10&accept-language=ru")
        geo_res = requests.get(geo_url, headers={'User-Agent': 'AstroApp/1.0'}, timeout=5)
        address = geo_res.json().get("address", {})
        city_name = address.get("city") or address.get("town") or address.get("village") or "Местность"
    except Exception:
        pass

    daily_data = weather_data.get("daily", {})
    return {
        "city": city_name,
        "temp": temp,
        "cloud_cover": cloud_cover,
        "sunrise": extract_time(first_of(daily_data, "sunrise")),
        "sunset": extract_time(first_of(daily_data, "sunset")),
        "moonrise": extract_time(first_of(daily_data, "moonrise")),
        "moonset": extract_time(first_of(daily_data, "moonset")),
        "moon_text": moon_phase_text(first_of(daily_data, "moon_phase")),
    }


def compute_planets(latitude, longitude):
    """
    Положение планет (библиотека ephem). Если ephem не установлена, возвращает None.
    Иначе список словарей: name, level (ok / warn), status, rise, set,
    alt (высота над горизонтом, градусы), daylight (True, если Солнце ещё мешает).
    rise и set равны None, если планета не пересекает горизонт в этой точке.
    """
    if ephem is None:
        return None

    obs = ephem.Observer()
    obs.lat = str(latitude)
    obs.lon = str(longitude)
    obs.date = ephem.now()   # текущее время UTC

    # Высота Солнца: пока оно высоко, планету в небе не увидеть
    sun = ephem.Sun()
    sun.compute(obs)
    sun_alt = math.degrees(sun.alt)

    planets = {
        "🌌 Юпитер": ephem.Jupiter(),
        "🪐 Сатурн": ephem.Saturn(),
        "♀️  Венера": ephem.Venus(),
        "♂️  Марс": ephem.Mars()
    }

    result = []
    for name, planet in planets.items():
        planet.compute(obs)
        # ВАЖНО: высоту берём ДО вызова next_rising/next_setting,
        # потому что они пересчитывают планету на момент события
        alt_now = math.degrees(planet.alt)

        if alt_now <= 0:
            level, status = "warn", "под горизонтом"
        elif sun_alt > -6:
            level, status = "warn", f"над горизонтом ({alt_now:.1f}°), но сейчас светло — не видно"
        elif alt_now < 10:
            level, status = "ok", f"ВИДНО, но низко ({alt_now:.1f}°) — мешает атмосфера"
        else:
            level, status = "ok", f"ВИДНО СЕЙЧАС (высота: {alt_now:.1f}°)"

        try:
            p_rise = ephem.localtime(obs.next_rising(planet)).strftime('%H:%M')
            p_set = ephem.localtime(obs.next_setting(planet)).strftime('%H:%M')
        except (ephem.AlwaysUpError, ephem.NeverUpError):
            p_rise = p_set = None

        result.append({"name": name, "level": level, "status": status, "rise": p_rise, "set": p_set,
                       "alt": alt_now, "daylight": sun_alt > -6})
    return result


# ---------- Телескоп ----------

def sky_brightness_for_bortle(bortle):
    """Яркость фона неба (mag/arcsec²) по шкале Бортля"""
    if bortle <= 2:
        return 22.0
    elif bortle <= 4:
        return 21.3
    elif bortle <= 6:
        return 19.5
    elif bortle <= 8:
        return 18.2
    return 17.0


def deep_sky_verdict(exit_pupil, sb_object, sky_brightness):
    """Вердикт по видимости объекта. Возвращает (уровень, текст). Уровни: bad / mid / good / great"""
    if exit_pupil < 0.5:
        return "bad", f"❌ НЕ ВИДНО: Картинка слишком темная из-за микроскопического зрачка ({exit_pupil} мм)."
    if exit_pupil > 7.5:
        return "mid", f"⚠️ СРЕДНЕ ВИДНО: Зрачок ({exit_pupil} мм) шире зрачка глаза, свет теряется."

    # НЕ ВИДНО: объект критически тусклый (слабее неба более чем на 2.0 mag)
    if sb_object > (sky_brightness + 2.0):
        return "bad", "❌ НЕ ВИДНО: Объект слишком блеклый. Полностью утонет в засветке этого уровня."
    # СРЕДНЕ ВИДНО: объект слабее неба (от +1.4 до +2.0 mag)
    if sb_object > (sky_brightness + 1.4):
        return "mid", "📐 СРЕДНЕ ВИДНО: На грани видимости. Потребуется боковое зрение и темновая адаптация глаза."
    # ХОРОШО ВИДНО: объекты с яркостью до +1.4 mag от фона неба
    if sb_object > (sky_brightness - 1.0):
        return "good", "👍 ХОРОШО ВИДНО: Объект уверенно выделяется на фоне неба. Будут заметны общие очертания и форма без спец-приемов."
    # ОТЛИЧНО ВИДНО: объект ярче неба
    return "great", "✨ ОТЛИЧНО ВИДНО: Превосходный контраст! Объект будет сочно и ярко выделяться на темном небе."


def fit_verdict(true_fov, size_arcmin):
    """Какая часть объекта помещается в поле зрения (по большей оси).
    Возвращает (уровень, процент, текст). Границы: 80–100 / 50–79 / 0–49 %."""
    percent = min(100, int(true_fov * 60 / size_arcmin * 100))
    if percent >= 80:
        return "great", percent, f"🔭 ПОМЕЩАЕТСЯ: объект хорошо виден целиком ({percent}% объекта в поле зрения)."
    if percent >= 50:
        return "mid", percent, f"🔭 ПОМЕЩАЕТСЯ ЛИШЬ НАПОЛОВИНУ: в поле зрения примерно {percent}% объекта."
    return "bad", percent, f"🔭 ВИДНА МЕНЬШЕ ПОЛОВИНЫ: в поле зрения только {percent}% объекта."


def planet_cheatsheet(current_mag):
    """
    Шпаргалка наблюдателя. Возвращает (вступление или None, список (объект, текст)).
    Объекты: saturn, jupiter, moon, venus, mars.
    """
    if current_mag <= 30:
        return None, [
            ("saturn", "🪐 Сатурн видно как: Яркая точка, рядом с ним его спутник Титан"),
            ("jupiter", "🌌 Юпитер видно так: Большая, яркая точка и 4 маленькие точки с ним, его спутники"),
            ("moon", "🌙 Луну видно так: Отлично помещается с запасом, объемная картинка. В полнолуние крайне рекомендуются фильтры из-за высокой яркости."),
            ("venus", "♀️  Венера видно как: Очень яркая, ослепительная точка. Фазу (серп) разобрать трудно."),
            ("mars", "♂️  Марс видно как: Едва заметная точка с оттенками оранжевого цвета."),
        ]
    elif current_mag <= 70:
        return None, [
            ("saturn", "🪐 Сатурн видно как: Уже видно не сам круглый объект. Видна точка с ушками, пельмень."),
            ("jupiter", "🌌 Юпитер видно так: Точка заметно больше, едва заметны пояса"),
            ("moon", "🌙 Луну видно так: Луна целиком помещается в окуляр. Так же рекомендуются фильтры в полнолуние."),
            ("venus", "♀️  Венера видно как: Крупная яркая точка, при хорошей атмосфере начинает угадываться фаза (серп или овал)."),
            ("mars", "♂️  Марс видно как: Небольшой оранжевый кругляшок, детали поверхности рассмотреть невозможно."),
        ]
    elif current_mag <= 130:
        return None, [
            ("saturn", "🪐 Сатурн видно как: Уже четко можно различить кольца и их тень"),
            ("jupiter", "🌌 Юпитер видно так: Значительный круглый объект. Видны облачные пояса. Рекомендуются фильтры для контраста."),
            ("moon", "🌙 Луну видно так: Можно более детально разглядеть Кратеры Луны."),
            ("venus", "♀️  Венера видно как: Отчетливо виден яркий светящийся серп (как маленькая Луна), но без деталей облаков."),
            ("mars", "♂️  Марс видно как: Оранжевый диск. В периоды противостояний можно попытаться поймать полярные шапки."),
        ]
    elif current_mag <= 150:
        return "Вот это труба,профессионально! Отличные увеличения! Обращайте внимание на атмосферу Земли.", [
            ("saturn", "🪐 Сатурн видно как: Отлично видны кольца, на краях начинает угадываться щель Кассини."),
            ("jupiter", "🌌 Юпитер видно так: Отлично заметен диск планеты, отчетливо видны две главные темные полосы облаков. Можно увидеть БКП. Рекомендуются фильтры для контраста."),
            ("venus", "♀️  Венера видно как: Большой, белый полудиск или серп.Высокая яркость."),
            ("mars", "♂️  Марс видно как: Небольшой, но четкий оранжевый диск, можно заметить намеки на моря. Все зависит от фазы противостояния."),
            ("moon", "🌙 Луну видно так: Отдельные кратеры занимают все поле зрения, видны горные цепи и трещины."),
        ]
    return "Просто невероятно! Вот это размерчик, настоящий планетник! Главный враг - атмосфера Земли.", [
        ("saturn", "🪐 Сатурн видно как: Роскошный вид. Уверенно видна щель Кассини в кольцах и тени от колец на диске планеты."),
        ("jupiter", "🌌 Юпитер видно так: Максимальная детализация. Хорошо видны облачные пояса, их неровности и Большое Красное Пятно (БКП)."),
        ("venus", "♀️  Венера видно как: Огромный, слепящий серп. Из-за экстремального блеска крайне рекомендуется использовать нейтральный фильтр."),
        ("mars", "♂️  Марс видно как: Самый капризный объект. Становятся отчетливо видны крупные темные материки (моря) и полярные шапки."),
        ("moon", "🌙 Луну видно так: Потрясающий эффект «прогулки по Луне». Можно детально разглядеть террасы кратеров и отличить их чашечки."),
    ]


def calculate_telescope(aperture, focal_scope, focal_eyepiece, afov, barlow, bortle, obj_choice, base):
    """
    Главный расчёт. obj_choice уже должен быть приведён через normalize_object_id().
    Бросает ValueError, если увеличения нет (окуляр длиннее трубы).
    """
    focal_eff = focal_scope * barlow                    # итоговое фокусное расстояние
    current_mag = int(focal_eff // focal_eyepiece)      # текущее увеличение
    if current_mag < 1:
        raise ValueError("Фокусное расстояние окуляра больше фокусного расстояния телескопа — "
                         "увеличения нет. Проверьте данные.")

    light_ratio = round(focal_eff / aperture, 1)        # светосила
    exit_pupil = round(aperture / current_mag, 1)       # выходной зрачок, мм
    true_fov = round(afov / current_mag, 2)             # истинное поле зрения, градусы
    min_mag = aperture / 7                              # пределы телескопа
    max_mag = int(aperture * 1.5)

    sky_brightness = sky_brightness_for_bortle(bortle)

    sb_object = 0.0
    obj_name = "Объект не найден в базе"
    object_found = obj_choice in base
    verdict = None
    fit = None
    fit_hint_eyepiece = None
    obj_kind = None
    if object_found:
        obj_data = base[obj_choice]
        # площадь эллипса по большой и малой осям (раньше брали круг по большой оси — это завышало площадь)
        area = math.pi * (obj_data["size"] * 60 / 2) * (obj_data["minor"] * 60 / 2)
        sb_object = round(obj_data["mag"] + 2.5 * math.log10(area), 1)
        obj_name = obj_data["name"]
        obj_kind = object_kind(obj_data["type"])
        if obj_data["type"] in EXTENDED_TYPES:
            sb_object = round(sb_object - 1.0, 1)
        verdict = deep_sky_verdict(exit_pupil, sb_object, sky_brightness)
        fit = fit_verdict(true_fov, obj_data["size"])
        if fit[1] < 80:
            # какой окуляр нужен, чтобы объект поместился почти целиком (80% по большой оси)
            need_fov = obj_data["size"] / 60 / 0.8            # градусы
            need_mag = afov / need_fov
            fit_hint_eyepiece = round(focal_eff / need_mag)   # фокус окуляра, мм

    return {
        "focal_eff": focal_eff,
        "current_mag": current_mag,
        "light_ratio": light_ratio,
        "exit_pupil": exit_pupil,
        "true_fov": true_fov,
        "min_mag": min_mag,
        "max_mag": max_mag,
        "over_limit": current_mag > max_mag,
        "sky_brightness": sky_brightness,
        "object_found": object_found,
        "obj_name": obj_name,
        "obj_choice": obj_choice,
        "obj_kind": obj_kind,
        "sb_object": sb_object,
        "verdict": verdict,
        "fit": fit,
        "fit_hint_eyepiece": fit_hint_eyepiece,
        "cheatsheet": planet_cheatsheet(current_mag),
    }
