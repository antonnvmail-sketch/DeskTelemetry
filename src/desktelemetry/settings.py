"""DeskTelemetry Settings."""
import argparse
from copy import deepcopy
from pathlib import Path
import sys
from threading import Thread

import gi
import psutil

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .appearance import dashboard_appearance
from .__main__ import parse_config
from .live_profile import revision, save_settings
from .settings_appearance import AppearanceForm
from .settings_forms import ModuleForm, WeatherForm
from .settings_profile import default_profile, load_profile


METRICS = (
    ("cpu", "Загрузка процессора", "Processor usage", "CPU"),
    ("ram", "Оперативная память", "Memory usage", "RAM"),
    ("disk", "Заполненность накопителей", "Disk usage", "Disk"),
    ("cpu_temperature", "Температура процессора", "Processor temperature", ""),
    ("uptime", "Время работы компьютера", "System uptime", "Uptime"),
    ("download", "Входящий сетевой трафик", "Incoming network traffic", "Download"),
    ("upload", "Исходящий сетевой трафик", "Outgoing network traffic", "Upload"),
)


class SettingsWindow(Adw.ApplicationWindow):
    def __init__(self, application, profile: Path):
        super().__init__(application=application, title="DeskTelemetry Settings",
                         default_width=580, default_height=660)
        self.profile = profile
        self.busy = False
        self.build()
        self.connect("close-request", lambda _window: self.busy)

    def t(self, ru, en):
        return en if self.language == "en" else ru

    def build(self):
        self.language = "legacy"
        self.toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.toolbar.add_top_bar(header)
        self.overlay = Adw.ToastOverlay(child=self.toolbar)
        self.set_content(self.overlay)

        loaded = False
        try:
            self.original = self.profile.read_bytes()
            self.settings, modules, self.initial_visibility = load_profile(self.original)
            appearance = dashboard_appearance(parse_config(self.original.decode()))
        except (OSError, ValueError) as error:
            description = (str(error) if isinstance(error, ValueError) and not isinstance(error, UnicodeError)
                           else "Проверьте путь, права доступа и кодировку файла.")
            self.toolbar.set_content(Adw.StatusPage(icon_name="dialog-error-symbolic",
                                                  title="Не удалось прочитать профиль", description=description))
        else:
            self.language = self.settings.get("language", "legacy")
            self.new_pages(modules, appearance)
            header.set_title_widget(Adw.WindowTitle(title="DeskTelemetry Settings"))
            self.toolbar.add_top_bar(Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE))
            loaded = True

        self.buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=12,
                              margin_bottom=12, margin_end=18)
        cancel = Gtk.Button(label=self.t("Отмена", "Cancel"))
        cancel.connect("clicked", lambda _button: self.close())
        apply = Gtk.Button(label=self.t("Применить", "Apply"), sensitive=loaded)
        apply.connect("clicked", lambda _button: self.apply(False))
        ok = Gtk.Button(label="OK", sensitive=loaded)
        ok.connect("clicked", lambda _button: self.apply(True))
        for button in (cancel, apply, ok):
            self.buttons.append(button)
        self.toolbar.add_bottom_bar(self.buttons)

    def new_pages(self, modules, appearance):
        self.stack = Adw.ViewStack()
        self.toolbar.set_content(self.stack)
        system = Adw.PreferencesPage()
        self.stack.add_titled(system, "system", self.t("Система", "System")).set_icon_name("computer-symbolic")
        self.appearance = AppearanceForm(self, appearance)
        system.add(self.appearance.group)
        group = Adw.PreferencesGroup(title=self.t("Показатели", "Metrics"))
        self.metrics = {}
        for key, ru, en, subtitle in METRICS:
            row = Adw.SwitchRow(title=self.t(ru, en), subtitle=subtitle, active=self.initial_visibility[key])
            group.add(row)
            self.metrics[key] = row
        system.add(group)
        self.add_disks(system)
        general = Adw.PreferencesGroup(title=self.t("Отображение", "Display"))
        self.languages = Adw.ComboRow(title=self.t("Язык", "Language"),
                                      model=Gtk.StringList.new(["Русский", "English"]),
                                      selected=int(self.language == "en"))
        if self.language == "legacy":
            self.languages.get_model().append("Как в профиле")
            self.languages.set_selected(2)
        self.units = Adw.ComboRow(title=self.t("Температура", "Temperature"),
                                  model=Gtk.StringList.new(["°C", "°F"]),
                                  selected=int(self.settings.get("temperature_unit") == "F"))
        general.add(self.languages)
        general.add(self.units)
        self.autostart = Adw.SwitchRow(title=self.t("Запускать при входе в систему", "Start at login"),
                                       active=self.settings.get("autostart", False))
        general.add(self.autostart)
        system.add(general)
        about = Adw.PreferencesGroup(title=self.t("О программе", "About"))
        about.add(Adw.ActionRow(title="DeskTelemetry 0.1.4", subtitle=self.t(
            "Создано для себя. Доступно каждому.", "Created for myself. Available to everyone.")))
        system.add(about)

        self.forms = {}
        for key, ru, en in (
            ("weather", "Погода", "Weather"), ("syncthing", "Syncthing", "Syncthing"),
            ("servers", "Серверы", "Servers"),
        ):
            module = modules.get(key, {})
            form = WeatherForm(module, self.t) if key == "weather" else ModuleForm(key, module, self.t)
            form.section.set_text(self.settings.get("section_titles", {}).get(key, ""))
            self.forms[key] = form
            tab = self.stack.add_titled(form.page, key, self.t(ru, en))
            tab.set_icon_name({"weather": "weather-clear-symbolic", "syncthing": "folder-symbolic",
                               "servers": "network-server-symbolic"}[key])
        self.base_forms = {key: form.values() for key, form in self.forms.items()}

    def add_disks(self, page):
        self.default_disks = [{"path": "/", "name": "Disk"}]
        selected = {disk["path"]: disk["name"] for disk in self.settings.get("disks", self.default_disks)}
        group = Adw.PreferencesGroup(title=self.t("Файловые системы", "File systems"))
        group.set_description(self.t("Выберите точки монтирования для строки Disk.", "Select mount points to show under Disk."))
        paths = dict.fromkeys([*selected, "/"])
        try:
            for disk in psutil.disk_partitions():
                # Already selected paths remain editable, including offline media.
                if disk.mountpoint.rstrip("/") in ("/boot/efi", "/efi", "/snap") or disk.mountpoint.startswith("/snap/"):
                    continue
                if disk.fstype in ("iso9660", "squashfs") or (disk.fstype == "udf" and disk.device.startswith("/dev/sr")):
                    continue
                paths.setdefault(disk.mountpoint, None)
        except OSError:
            pass
        self.disks = {}
        for path in paths:
            toggle = Adw.ExpanderRow(title=path, show_enable_switch=True, enable_expansion=path in selected)
            name = Adw.EntryRow(title=self.t("Имя на панели", "Dashboard label"),
                                text=selected.get(path, Path(path).name[:16] or "Disk"))
            toggle.add_row(name)
            group.add(toggle)
            self.disks[path] = toggle, name
        page.add(group)

    def draft(self):
        result = deepcopy(self.settings)
        sections = {"system": self.appearance.section, **{k: f.section for k, f in self.forms.items()}}
        titles = {k: row.get_text().strip() for k, row in sections.items() if row.get_text().strip()}
        if titles or "section_titles" in result:
            result["section_titles"] = titles
        result["autostart"] = self.autostart.get_active()
        appearance = self.appearance.changes()
        if appearance:
            result["appearance"] = appearance
        visibility = {key: row.get_active() for key, row in self.metrics.items()}
        if visibility != self.initial_visibility:
            result["visibility"] = visibility
        disks = [{"path": path, "name": name.get_text().strip()}
                 for path, (toggle, name) in self.disks.items() if toggle.get_enable_expansion()]
        if visibility["disk"] and not disks:
            raise ValueError(self.t("Выберите хотя бы одну файловую систему.", "Select at least one file system."))
        if disks != self.settings.get("disks", self.default_disks):
            result["disks"] = disks
        language = ("ru", "en", "legacy")[self.languages.get_selected()]
        if language != self.language:
            result["language"] = language
        unit = ("C", "F")[self.units.get_selected()]
        if unit != self.settings.get("temperature_unit", "C"):
            result["temperature_unit"] = unit
        modules = result.get("modules", {})
        for key, form in self.forms.items():
            values = form.values()
            changed = {field: value for field, value in values.items() if value != self.base_forms[key][field]}
            if changed:
                modules.setdefault(key, {}).update(changed)
        if modules:
            result["modules"] = modules
        return result

    def show_message(self, message):
        toast = Adw.Toast(title=message)
        toast.set_use_markup(False)
        self.overlay.add_toast(toast)

    def apply(self, close: bool):
        try:
            draft = self.draft()
        except ValueError as error:
            self.show_message(str(error))
            return
        if draft == self.settings:
            if close:
                self.close()
            return
        self.busy = True
        self.buttons.set_sensitive(False)
        self.stack.set_sensitive(False)

        def work():
            try:
                online = save_settings(self.profile, self.original, draft)
            except (ValueError, OSError) as error:
                GLib.idle_add(finish, None, str(error))
            else:
                GLib.idle_add(finish, online, None)

        def finish(online, error):
            self.busy = False
            self.buttons.set_sensitive(True)
            self.stack.set_sensitive(True)
            if error is not None:
                self.show_message(error)
                return
            if close:
                self.close()
                return
            current_page = self.stack.get_visible_child_name()
            self.build()
            self.stack.set_visible_child_name(current_page)
            self.show_message(
                self.t("Настройки применены.", "Settings applied.") if online else
                self.t("Сохранено. Панель прочитает настройки при запуске.", "Saved. The dashboard will load the settings at startup.")
            )

        Thread(target=work, daemon=True).start()


def main() -> int:
    parser = argparse.ArgumentParser(description="DeskTelemetry Settings")
    parser.add_argument("--config", type=Path, default=default_profile(), help="путь к YAML-профилю")
    args = parser.parse_args()
    profile = args.config.resolve()

    Gtk.init()
    if Gdk.Display.get_default() is None:
        print("Нет доступа к графическому сеансу. Запустите приложение из терминала GNOME.", file=sys.stderr)
        return 1

    app_id = "org.desktelemetry.Settings"
    if profile != default_profile().resolve():
        app_id += ".p" + revision(str(profile).encode())[:16]
    application = Adw.Application(application_id=app_id, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def activate(app):
        window = app.get_active_window() or SettingsWindow(app, profile)
        window.present()

    application.connect("activate", activate)
    return application.run([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
