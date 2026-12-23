"""Edit and preview the dashboard title and logo in Settings."""
from base64 import b64encode
from pathlib import Path

from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk

from .appearance import LOGO_HEIGHT, LOGO_WIDTH


LOGOS = ("custom", "none")


def read_logo(path: Path) -> bytes:
    if not path.is_file() or path.stat().st_size > 10 * 1024**2:
        raise ValueError
    image_format, width, height = GdkPixbuf.Pixbuf.get_file_info(str(path))
    if (image_format is None or image_format.get_name() not in ("png", "jpeg", "webp")
            or not 0 < width <= 4096 or not 0 < height <= 4096):
        raise ValueError
    image = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), LOGO_WIDTH, LOGO_HEIGHT, True)
    if not image.get_has_alpha():
        image = image.add_alpha(False, 0, 0, 0)
    canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, LOGO_WIDTH, LOGO_HEIGHT)
    canvas.fill(0)
    width, height = image.get_width(), image.get_height()
    image.copy_area(0, 0, width, height, canvas, (LOGO_WIDTH - width) // 2, (LOGO_HEIGHT - height) // 2)
    saved, png = canvas.save_to_bufferv("png", [], [])
    if not saved:
        raise ValueError
    return png


class AppearanceForm:
    def __init__(self, window, appearance):
        self.window = window
        self.initial = appearance
        self.png = appearance.png
        t = window.t
        self.group = Adw.PreferencesGroup(title=t("Заголовок дашборда", "Dashboard header"))
        self.title = Adw.EntryRow(title=t("Название компьютера", "Computer name"), text=appearance.title)
        self.logos = Adw.ComboRow(title=t("Логотип", "Logo"),
                                 model=Gtk.StringList.new([t("Свой", "Custom"), t("Без логотипа", "No logo")]))
        self.logos.set_selected(LOGOS.index(appearance.logo))
        self.preview = Gtk.Image(pixel_size=34)
        self.preview.set_size_request(LOGO_WIDTH, LOGO_HEIGHT)
        self.choose = Gtk.Button(label=t("Выбрать файл…", "Choose file…"), valign=Gtk.Align.CENTER)
        self.choose.connect("clicked", self.choose_file)
        self.file_row = Adw.ActionRow(title=t("Изображение логотипа", "Logo image"), subtitle="PNG, JPEG, WebP")
        self.file_row.add_prefix(self.preview)
        self.file_row.add_suffix(self.choose)
        self.group.add(self.title)
        self.section = Adw.EntryRow(title=t("Название раздела", "Section name"),
                                    text=window.settings.get("section_titles", {}).get("system", ""))
        self.group.add(self.section)
        self.group.add(self.logos)
        self.group.add(self.file_row)
        self.logos.connect("notify::selected", lambda *_: self.update_preview())
        self.update_preview()

    def update_preview(self):
        logo = LOGOS[self.logos.get_selected()]
        self.file_row.set_visible(logo != "none")
        try:
            if logo == "custom" and self.png is not None:
                texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(self.png))
            else:
                texture = None
        except GLib.Error:
            texture = None
        if texture is None:
            self.preview.set_from_icon_name("image-x-generic-symbolic")
        else:
            self.preview.set_from_paintable(texture)

    def choose_file(self, _button):
        dialog = Gtk.FileChooserNative(title=self.window.t("Выбрать логотип", "Choose a logo"),
                                       transient_for=self.window, modal=True,
                                       action=Gtk.FileChooserAction.OPEN)
        images = Gtk.FileFilter(name="PNG, JPEG, WebP")
        for mime_type in ("image/png", "image/jpeg", "image/webp"):
            images.add_mime_type(mime_type)
        dialog.add_filter(images)

        def selected(chooser, response):
            if response == Gtk.ResponseType.ACCEPT:
                file = chooser.get_file()
                path = file.get_path() if file is not None else None
                try:
                    if path is None:
                        raise ValueError
                    self.png = read_logo(Path(path))
                except (OSError, ValueError, GLib.Error):
                    self.window.show_message(self.window.t(
                        "Не удалось открыть изображение. Выберите PNG, JPEG или WebP до 10 МБ и 4096 × 4096.",
                        "Could not open the image. Choose a PNG, JPEG or WebP up to 10 MB and 4096 × 4096.",
                    ))
                else:
                    self.logos.set_selected(LOGOS.index("custom"))
                    self.update_preview()
            chooser.destroy()

        dialog.connect("response", selected)
        dialog.show()

    def changes(self) -> dict:
        title = self.title.get_text().strip()
        logo = LOGOS[self.logos.get_selected()]
        png = self.png if logo == "custom" else None
        if (title, logo, png) == (self.initial.title, self.initial.logo, self.initial.png):
            return {}
        if logo == "custom" and png is None:
            raise ValueError(self.window.t("Выберите файл логотипа.", "Choose a logo image."))
        result = {"title": title, "logo": logo}
        if png is not None:
            result["logo_png"] = b64encode(png).decode("ascii")
        return result
