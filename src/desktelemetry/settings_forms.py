"""Editable module pages for the current collectors."""
from copy import deepcopy

from gi.repository import Adw, Gtk

from .weather import MAX_LOCATIONS


def entry(group, title, value):
    row = Adw.EntryRow(title=title, text="" if value is None else str(value))
    group.add(row)
    return row


class WeatherForm:
    fields = (
        ("name", "Название", "Name", str),
        ("latitude", "Широта", "Latitude", float),
        ("longitude", "Долгота", "Longitude", float),
    )

    def __init__(self, module, translate):
        self.t = translate
        self.page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup()
        self.page.add(group)
        self.toggle = Adw.SwitchRow(title=self.t("Показывать на дашборде", "Show on dashboard"),
                                    active=module.get("enabled", False))
        group.add(Adw.ActionRow(title="Open-Meteo · CC BY 4.0", subtitle=self.t("Включите город и укажите координаты. Они передаются Open-Meteo.", "Enable a city and enter coordinates. These are sent to Open-Meteo.")))
        group.add(self.toggle)
        self.section = entry(group, self.t("Название раздела", "Section name"), "")

        cities = Adw.PreferencesGroup(title=self.t("Города", "Cities"))
        self.page.add(cities)
        self.items = []
        locations = module.get("locations", [])
        for index in range(MAX_LOCATIONS):
            source = locations[index] if index < len(locations) else {"enabled": False}
            label = self.t(f"Город {index + 1}", f"City {index + 1}")
            row = Adw.ExpanderRow(title=label, use_markup=False)
            show_label = self.t(f"Показывать город {index + 1}", f"Show city {index + 1}")
            toggle = Gtk.Switch(active=source.get("enabled", True), valign=Gtk.Align.CENTER,
                                tooltip_text=show_label)
            toggle.update_property([Gtk.AccessibleProperty.LABEL], [show_label])
            row.add_suffix(toggle)
            fields = {}
            for key, ru, en, _convert in self.fields:
                value = source.get(key)
                field = Adw.EntryRow(title=self.t(ru, en), text="" if value is None else str(value))
                fields[key] = field
                row.add_row(field)
            name = fields["name"]
            row.set_title(name.get_text().strip() or label)
            name.connect("changed", lambda field, row=row, label=label:
                         row.set_title(field.get_text().strip() or label))
            cities.add(row)
            self.items.append((source, toggle, fields))

    def values(self):
        locations = []
        for index, (source, toggle, fields) in enumerate(self.items, 1):
            location = deepcopy(source)
            if toggle.get_active() != source.get("enabled", True):
                location["enabled"] = toggle.get_active()
            for key, ru, en, convert in self.fields:
                value = fields[key].get_text().strip()
                original = source.get(key)
                if value == ("" if original is None else str(original)):
                    continue
                try:
                    location[key] = convert(value) if value else None
                except ValueError:
                    raise ValueError(self.t(f"Город {index}: проверьте поле «{ru}».",
                                            f"City {index}: check the {en} field.")) from None
            locations.append(location)
        return {"enabled": self.toggle.get_active(), "locations": locations}


class ModuleForm:
    def __init__(self, key, module, translate):
        self.key = key
        self.t = translate
        self.page = Adw.PreferencesPage()
        self.group = Adw.PreferencesGroup()
        self.page.add(self.group)
        self.toggle = Adw.SwitchRow(title=self.t("Показывать на дашборде", "Show on dashboard"),
                                    active=module.get("enabled", False))
        self.group.add(self.toggle)
        self.section = entry(self.group, self.t("Название раздела", "Section name"), "")
        self.sync_buttons = module.get("sync_buttons", [])
        if "sync_buttons" not in module and module.get("archive_status_file"):
            self.sync_buttons = ["thunderbird-archive"]
        self.fields = {}
        self.items = []
        if key == "syncthing":
            self.group.add(Adw.ActionRow(title=self.t("Требуется работающий Syncthing", "Requires Syncthing"), subtitle=self.t("Добавьте папку и укажите путь к config.xml или имя переменной с ключом API.", "Add a folder and enter the config.xml path or the API key variable name.")))
            self.list_key = "folders"
            self.item_fields = [("name", "Название или ID папки", "Folder name or ID", str)]
            for field, ru, en, default in (
                ("endpoint", "Локальный адрес", "Local address", "http://127.0.0.1:8384"),
                ("peer", "Имя или ID второго устройства", "Peer name or ID", None),
                ("api_key_config", "Путь к config.xml", "Path to config.xml", None),
                ("api_key_env", "Переменная для ключа API", "API key environment variable", "DESKTELEMETRY_SYNCTHING_API_KEY"),
            ):
                self.fields[field] = entry(self.group, self.t(ru, en), module.get(field, default)), default
        else:
            self.list_key = "targets"
            self.item_fields = [
                ("name", "Название", "Name", str),
                ("host", "SSH-алиас или адрес", "SSH alias or host", str),
                ("username", "Пользователь", "User", str),
                ("port", "Порт", "Port", int),
                ("jump_host", "SSH-алиас переходника", "Jump host alias", str),
                ("identity_file", "Путь к ключу", "Key path", str),
            ]

        self.footer = Adw.PreferencesGroup()
        add = Gtk.Button(label=self.t("Добавить", "Add"), halign=Gtk.Align.START)
        add.connect("clicked", lambda _button: self.add_item({}))
        self.footer.add(add)
        self.page.add(self.footer)
        for item in module.get(self.list_key, []):
            self.add_item({"name": item} if key == "syncthing" else item)

    def add_item(self, source):
        self.page.remove(self.footer)
        group = Adw.PreferencesGroup()
        rows = {key: entry(group, self.t(ru, en), source.get(key))
                for key, ru, en, _convert in self.item_fields}
        if self.key == "syncthing":
            toggle = Adw.SwitchRow(title=self.t("Показывать кнопку Sync", "Show Sync button"),
                                   active=source.get("name") in self.sync_buttons)
            toggle.set_subtitle(self.t("Проверить изменения в папке. Пауза не снимается.",
                                       "Scan the folder for changes. Paused folders stay paused."))
            if source.get("name") == "thunderbird-archive":
                toggle.set_subtitle(self.t("Для архива нужны локальные сценарии Thunderbird и закрытая почта.",
                                           "Requires local archive helpers and Thunderbird to be closed."))
            group.add(toggle)
            rows["sync"] = toggle
        item = (group, source, rows)
        self.items.append(item)
        remove = Gtk.Button(label=self.t("Удалить", "Remove"), halign=Gtk.Align.END)
        remove.connect("clicked", lambda _button: self.remove_item(item))
        group.add(remove)
        self.page.add(group)
        self.page.add(self.footer)

    def remove_item(self, item):
        self.items.remove(item)
        self.page.remove(item[0])

    def values(self):
        result = {"enabled": self.toggle.get_active()}
        result.update({key: row.get_text().strip() or default
                       for key, (row, default) in self.fields.items()})
        items = []
        for _group, source, rows in self.items:
            item = deepcopy(source)
            for key, ru, en, convert in self.item_fields:
                text = rows[key].get_text().strip()
                original = source.get(key)
                if text == ("" if original is None else str(original)):
                    continue
                try:
                    item[key] = convert(text) if text else None
                except ValueError:
                    raise ValueError(self.t(f"Проверьте поле «{ru}».", f"Check the {en} field.")) from None
            if self.key == "servers":
                item.setdefault("host", None)
            items.append(item.get("name") or "" if self.key == "syncthing" else item)
        if self.key == "syncthing":
            result["sync_buttons"] = [name for name, (_, _, rows) in zip(items, self.items)
                                      if rows["sync"].get_active() and name]
        result[self.list_key] = items
        return result
