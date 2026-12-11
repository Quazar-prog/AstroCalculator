"""Астрокалькулятор: версия с окном (CustomTkinter). Расчёты лежат в astro_core.py"""

import queue
import threading

import customtkinter as ctk
from PIL import Image, ImageTk

import astro_core as core

# Популярные апертуры (мм) -> типичное фокусное расстояние (мм).
# Значения примерные: поправь под свои трубы. Список можно свободно дополнять.
APERTURES = {
    "50": "600",
    "60": "700",
    "70": "700",
    "76": "700",
    "90": "900",
    "102": "1000",
    "114": "500",
    "127": "1500",
    "130": "650",
    "150": "750",
    "200": "1000",
}

# Цвета для тёмной темы
COLORS = {
    "green": "#4ade80",
    "red": "#f87171",
    "yellow": "#facc15",
    "cyan": "#22d3ee",
    "white": "#e5e7eb",
    "orange": "#fb923c",
    "gray": "#9ca3af",
}
LEVEL_COLOR = {"ok": "green", "warn": "yellow", "bad": "red", "mid": "yellow", "good": "cyan", "great": "green"}
PLANET_COLOR = {"saturn": "cyan", "jupiter": "cyan", "moon": "yellow", "venus": "white", "mars": "orange"}


LOW_ALT = 20     # ниже этой высоты (градусы) планета считается «низко над горизонтом»
ICON_SIZE = 36   # размер значков планет (px при масштабе 100%)
PLANET_KEYS = {"Юпитер": "jupiter", "Сатурн": "saturn", "Венера": "venus", "Марс": "mars"}


def planet_status_color(p):
    """Цвет статуса планеты: красный (под горизонтом), жёлтый (низко или ещё светло), зелёный (высоко)"""
    if p["alt"] <= 0:
        return "red"
    if p["daylight"] or p["alt"] < LOW_ALT:
        return "yellow"
    return "green"


def strip_icon(text):
    """Убирает эмодзи в начале строки: '🪐 Сатурн видно...' -> 'Сатурн видно...'"""
    return text.split(" ", 1)[1].lstrip() if " " in text else text


def clean(text):
    """Убирает «тяжёлые» эмодзи (выше U+FFFF): на части Linux-систем они роняют Tkinter"""
    return "".join(ch for ch in text if ord(ch) <= 0xFFFF)


def read_float(entry, name, min_value=None, max_value=None):
    """Читает число из поля. Понимает запятую. При ошибке бросает ValueError с понятным текстом"""
    raw = entry.get().strip().replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"Поле «{name}»: введите число.")
    if min_value is not None and value < min_value:
        raise ValueError(f"Поле «{name}»: значение должно быть не меньше {min_value}.")
    if max_value is not None and value > max_value:
        raise ValueError(f"Поле «{name}»: значение должно быть не больше {max_value}.")
    return value


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Астрокалькулятор")
        self.geometry("1050x720")
        self.minsize(900, 600)

        self.base = {}
        self.queue = queue.Queue()
        self.icons = {}
        self.load_icons()

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.build_form()
        self.build_output()
        self.load_base()

    # ---------- Интерфейс ----------

    def label(self, parent, text):
        ctk.CTkLabel(parent, text=text, anchor="w").pack(fill="x", padx=15, pady=(8, 0))

    def build_form(self):
        form = ctk.CTkScrollableFrame(self, width=300)
        form.grid(row=0, column=0, sticky="ns", padx=(10, 5), pady=10)

        ctk.CTkLabel(form, text="Телескоп", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(5, 0))

        self.label(form, "Апертура, мм (выберите или впишите свою)")
        self.aperture = ctk.CTkComboBox(form, values=list(APERTURES), command=self.on_aperture)
        self.aperture.set("")
        self.aperture.pack(fill="x", padx=15)

        self.label(form, "Фокусное расстояние телескопа, мм")
        self.focal = ctk.CTkEntry(form)
        self.focal.pack(fill="x", padx=15)
        self.hint = ctk.CTkLabel(form, text="", text_color="gray", anchor="w", wraplength=270, justify="left")
        self.hint.pack(fill="x", padx=15)

        self.label(form, "Фокусное расстояние окуляра, мм")
        self.eyepiece = ctk.CTkEntry(form)
        self.eyepiece.pack(fill="x", padx=15)

        self.label(form, "AFOV окуляра (не знаете: 52)")
        self.afov = ctk.CTkEntry(form)
        self.afov.insert(0, "52")
        self.afov.pack(fill="x", padx=15)

        self.label(form, "Барлоу / редуктор (нет: 1)")
        self.barlow = ctk.CTkEntry(form)
        self.barlow.insert(0, "1")
        self.barlow.pack(fill="x", padx=15)

        self.label(form, "Засветка по шкале Бортля (1–9)")
        self.bortle = ctk.CTkComboBox(form, values=[str(i) for i in range(1, 10)])
        self.bortle.set("5")
        self.bortle.pack(fill="x", padx=15)

        self.label(form, "Объект NGC (NGC224, NGC1976)")
        obj_row = ctk.CTkFrame(form, fg_color="transparent")
        obj_row.pack(fill="x", padx=15)
        ctk.CTkLabel(obj_row, text="NGC", width=42, anchor="w",
                     font=ctk.CTkFont(weight="bold")).pack(side="left")
        self.obj = ctk.CTkEntry(obj_row, placeholder_text="если нет, оставить пустым ")
        self.obj.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(form, text="Рассчитать", command=self.calculate).pack(fill="x", padx=15, pady=(18, 5))

        ctk.CTkLabel(form, text="Погода и планеты", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(20, 0))

        self.label(form, "Широта (например, 43.58)")
        self.lat = ctk.CTkEntry(form)
        self.lat.pack(fill="x", padx=15)

        self.label(form, "Долгота (например, 39.72)")
        self.lon = ctk.CTkEntry(form)
        self.lon.pack(fill="x", padx=15)

        self.weather_btn = ctk.CTkButton(form, text="Показать погоду и планеты", command=self.start_weather)
        self.weather_btn.pack(fill="x", padx=15, pady=(18, 5))

        self.status = ctk.CTkLabel(form, text="", anchor="w", wraplength=270, justify="left")
        self.status.pack(fill="x", padx=15, pady=(10, 5))

    def build_output(self):
        self.out = ctk.CTkTextbox(self, wrap="word", font=ctk.CTkFont(size=14))
        self.out.grid(row=0, column=1, sticky="nsew", padx=(5, 10), pady=10)
        for name, color in COLORS.items():
            self.out.tag_config(name, foreground=color)
        self.out._textbox.tag_config(
            "scope_line",
            lmargin1=self.scope_px + 100,
            lmargin2=self.scope_px + 100,
            spacing1=2,
            spacing3=2,
        )
        self.out._textbox.tag_config("item", lmargin2=self.icon_px + 11)
        self.out._textbox.tag_config("detail", lmargin1=self.icon_px + 11, lmargin2=self.icon_px + 11)
        self.out._textbox.tag_config("heading", justify="center", spacing1=6, spacing3=6)
        self.out.configure(state="disabled")
        
    # ---------- Вывод ----------

    def write(self, text="", color=None, *extra_tags):
        """Строка в окно результатов. extra_tags: 'heading' (по центру), 'detail' (с отступом под значком)"""
        tags = ((color,) if color else ()) + extra_tags
        self.out.configure(state="normal")
        self.out.insert("end", clean(text) + "\n", tags)
        self.out.configure(state="disabled")
        self.out.see("end")

    def write_heading(self, text, color="white"):
        """Заголовок раздела: по центру, с воздухом сверху и снизу, без чёрточек"""
        self.write(text, color, "heading")

    def clear(self):
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        self.out.configure(state="disabled")

    def set_status(self, text, color="white"):
        self.status.configure(text=clean(text), text_color=COLORS[color])

    # ---------- Значки планет ----------

    def load_icons(self):
        """Берёт картинки из папки images/ (saturn.png, jupiter.png, moon.png, venus.png, mars.png).
        Если какой-то картинки нет, строка просто выводится без значка."""
        try:
            scale = self._get_window_scaling()
        except Exception:
            scale = 1.0
        self.icon_px = int(ICON_SIZE * scale)
        for key in PLANET_COLOR:
            try:
                img = Image.open(core.resource_path(f"images/{key}.png")).convert("RGBA")
                img = img.resize((self.icon_px, self.icon_px), Image.LANCZOS)
                self.icons[key] = ImageTk.PhotoImage(img)   # ссылку нужно хранить, иначе картинка пропадёт
            except (FileNotFoundError, OSError):
                pass
        self.scope_px = int(110 * scale)
        try:
            scope_img = Image.open(core.resource_path("images/telescope.png")).convert("RGBA")
            scope_img = scope_img.resize((self.scope_px, self.scope_px), Image.LANCZOS)
            self.icons["telescope"] = ImageTk.PhotoImage(scope_img)
        except Exception as e:
            print("Ищу по пути:", core.resource_path("images/telescope.png"))
            print("Ошибка загрузки telescope.png:", repr(e))
        # картинки туманности и галактики для блока «наблюдение глубокого космоса»
        self.deep_px = int(90 * scale)
        for key in ("nebula", "galaxy", "star"):
            try:
                img = Image.open(core.resource_path(f"images/{key}.png")).convert("RGBA")
                img = img.resize((self.deep_px, self.deep_px), Image.LANCZOS)
                self.icons[key] = ImageTk.PhotoImage(img)
            except (FileNotFoundError, OSError):
                pass   # нет картинки — блок выведется обычными строками

    def write_icon_line(self, key, text, color=None, strip=True):
        """Строка со значком планеты слева. Без картинки выводит обычный текст"""
        icon = self.icons.get(key)
        box = self.out._textbox
        self.out.configure(state="normal")
        if icon:
            start = box.index("end-1c")
            box.image_create("end", image=icon, align="center", padx=4, pady=2)
            body = " " + (strip_icon(text) if strip else text)
            self.out.insert("end", clean(body) + "\n", color if color else ())
            box.tag_add("item", start, "end-1c")
        else:
            self.out.insert("end", clean(text) + "\n", color if color else ())
        self.out.configure(state="disabled")
        self.out.see("end")
    def write_telescope_block(self, lines, key="telescope"):
        """Блок: картинка слева, зелёные строки справа (телескоп, туманность или галактика)"""
        icon = self.icons.get(key)
        box = self.out._textbox
        self.out.configure(state="normal")
        if icon and lines:
            row = ctk.CTkFrame(box, fg_color="transparent")
            ctk.CTkLabel(row, image=icon, text="").pack(side="left", padx=(6, 16), pady=2)

            text_col = ctk.CTkFrame(row, fg_color="transparent")
            text_col.pack(side="left", anchor="w")
            line_font = ctk.CTkFont(size=14)
            for line in lines:
                ctk.CTkLabel(
                    text_col,
                    text=clean(line),
                    text_color=COLORS["green"],
                    font=line_font,
                    anchor="w",
                ).pack(anchor="w", pady=1)

            box.window_create("end", window=row, padx=4, pady=2)
            box.insert("end", "\n")
        else:
            for line in lines:
                self.write(line, "green")
        self.out.configure(state="disabled")
        self.out.see("end")
    # ---------- Загрузка каталога ----------

    def load_base(self):
        try:
            self.base = core.load_astro_base()
            self.set_status(f"Каталог загружен: {len(self.base)} объектов.", "green")
        except FileNotFoundError as e:
            self.base = {}
            self.set_status(f"Ошибка каталога: {e}", "red")

    # ---------- Действия ----------

    def on_aperture(self, choice):
        """Выбрали апертуру: сразу подставляем типичный фокус (его можно переписать вручную)"""
        self.focal.delete(0, "end")
        self.focal.insert(0, APERTURES[choice])
        self.hint.configure(text=f"Фокус {APERTURES[choice]} мм подставлен автоматически. "
                                 f"Если у вас другой, впишите свой.")

    def calculate(self):
        try:
            aperture = read_float(self.aperture, "Апертура", min_value=1)
            focal_scope = read_float(self.focal, "Фокус телескопа", min_value=1)
            focal_eyepiece = read_float(self.eyepiece, "Фокус окуляра", min_value=1)
            afov = read_float(self.afov, "AFOV", min_value=1)
            barlow = read_float(self.barlow, "Барлоу", min_value=0.1)
            bortle = int(read_float(self.bortle, "Бортль", min_value=1, max_value=9))
            digits = self.obj.get().strip().upper().replace("NGC", "").strip()
            if digits and not digits.isdigit():
                raise ValueError("Поле «NGC»: введите только цифры номера (например, 224).")
            user_input = f"NGC{digits}" if digits else ""
            result = core.calculate_telescope(aperture, focal_scope, focal_eyepiece, afov, barlow,
                                              bortle, core.normalize_object_id(user_input), self.base)
        except ValueError as e:
            self.set_status(str(e), "red")
            return

        self.set_status("Расчёт выполнен.", "green")
        self.clear()
        self.show_results(result, user_input, bortle)

    def show_results(self, r, user_input, bortle):
        if r["over_limit"]:
            self.write("⚠️  ПРЕДУПРЕЖДЕНИЕ: превышено максимальное полезное увеличение телескопа!", "red")
            self.write(f"Текущее увеличение: {r['current_mag']}х, а предел вашего телескопа: {r['max_mag']}х.", "red")
            self.write("Изображение будет слишком темным и размытым, сфокусироваться не удастся.\n", "red")

        scope_lines = [
            f"{r['focal_eff']} мм  - итоговое фокусное расстояние телескопа",
            f"x {r['current_mag']}  - итоговое увеличение (крат)",
            f"f/ {r['light_ratio']}  - светосила трубы",
            f"{r['exit_pupil']} мм  - выходной зрачок",
            f"{r['true_fov']} °  - поле зрения в окуляре",
        ]
        self.write_telescope_block(scope_lines)

        self.write()
        self.write_heading("Шпаргалка наблюдателя (планеты и Луна)")
        intro, items = r["cheatsheet"]
        if intro:
            self.write(intro)
        for key, text in items:
            self.write_icon_line(key, text, PLANET_COLOR[key])

        self.write()
        self.write_heading("НАБЛЮДЕНИЕ ГЛУБОКОГО КОСМОСА", "green")
        if r["object_found"]:
            deep_lines = [
                f"Выбран объект: {r['obj_name']} ({r['obj_choice']})",
                f"Поверхностная яркость объекта: {r['sb_object']} mag/arcsec²",
                f"Яркость фона неба (Бортль {bortle}): {r['sky_brightness']} mag/arcsec²",
            ]
            if r["obj_kind"]:
                self.write_telescope_block(deep_lines, key=r["obj_kind"])
            else:
                for line in deep_lines:
                    self.write(line, "green")
           
            level, text = r["verdict"]
            self.write("\nВердикт по видимости объекта:")
            self.write(clean(text).strip(), LEVEL_COLOR[level])
            fit_level, fit_percent, fit_text = r["fit"]
            self.write("\nПоле зрения и размер объекта:")
            self.write(clean(fit_text).strip(), LEVEL_COLOR[fit_level])
            if r["fit_hint_eyepiece"]:
                self.write(f"Чтобы объект поместился, попробуйте окуляр около {r['fit_hint_eyepiece']} мм.", "yellow")
        elif user_input:
            self.write(f"⚠️  Объект «{user_input}» не найден в базе (или в базе нет его яркости/размера).", "yellow")
        else:
            self.write("Объект не выбран. Данные по планетам и Луне выше от этого не зависят.", "yellow")

    # ---------- Погода и планеты (в отдельном потоке, чтобы окно не зависало) ----------

    def start_weather(self):
        try:
            latitude = read_float(self.lat, "Широта")
            longitude = read_float(self.lon, "Долгота")
            core.validate_coordinates(latitude, longitude)
        except ValueError as e:
            self.set_status(str(e), "red")
            return

        self.weather_btn.configure(state="disabled")
        self.set_status("Запрашиваю погоду...", "cyan")
        threading.Thread(target=self.weather_worker, args=(latitude, longitude), daemon=True).start()
        self.after(200, self.poll_weather)

    def weather_worker(self, latitude, longitude):
        weather, error = None, None
        try:
            if not core.check_internet():
                raise RuntimeError("нет подключения к интернету")
            weather = core.fetch_weather(latitude, longitude)
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
        # Планеты считаются без интернета, поэтому показываем их в любом случае
        try:
            planets = core.compute_planets(latitude, longitude)
        except Exception as e:
            planets = None
            error = (error + "; " if error else "") + f"планеты: {e}"
        self.queue.put((latitude, longitude, weather, error, planets))

    def poll_weather(self):
        try:
            latitude, longitude, weather, error, planets = self.queue.get_nowait()
        except queue.Empty:
            self.after(200, self.poll_weather)
            return

        self.weather_btn.configure(state="normal")
        self.clear()

        if weather:
            self.set_status("Погода получена.", "green")
            self.write_heading("АСТРО-СВОДКА ПОГОДЫ И ЭФЕМЕРИД", "cyan")
            self.write(f"Место: {weather['city']} ({latitude}, {longitude})", "green")
            self.write(f"Температура: {weather['temp']}°C", "green")
            self.write(f"Облачность на текущий момент: {weather['cloud_cover']}%", "green")
            self.write()
            self.write(f"Рассвет: {weather['sunrise']}   |   Закат: {weather['sunset']}", "yellow")
            self.write()
            self.write_icon_line("moon", f"Фаза Луны: {clean(weather['moon_text']).strip()}", "yellow", strip=False)
            self.write(f"Восход Луны: {weather['moonrise']}   |   Заход Луны: {weather['moonset']}", "yellow", "detail")
            self.write()
            level, text = core.cloud_verdict(weather["cloud_cover"])
            self.write(text, LEVEL_COLOR[level])
        else:
            self.set_status(f"Погода недоступна ({error}).", "red")
            self.write(f"[ОШИБКА СЕТИ]: {error}", "red")

        self.write()
        self.write_heading("ПОЛОЖЕНИЕ ПЛАНЕТ", "cyan")
        if planets is None:
            self.write("Библиотека ephem не установлена. Установите:  pip install ephem", "yellow")
        else:
            self.write_heading("(время восхода и захода — по часам вашего компьютера)", "gray")
            self.write()
            for p in planets:
                key = next((k for n, k in PLANET_KEYS.items() if n in p["name"]), None)
                self.write_icon_line(key, p["name"], "cyan")
                if p["rise"] is None:
                    self.write("Не пересекает горизонт в данной точке", None, "detail")
                else:
                    self.write(f"Восход: {p['rise']}   |   Заход: {p['set']}", None, "detail")
                self.write(f"Статус: {p['status']}", planet_status_color(p), "detail")
                self.write()


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    App().mainloop()
