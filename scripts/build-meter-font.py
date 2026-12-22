"""Generate the small, project-local font used for rounded Conky bars."""

from pathlib import Path
from tempfile import NamedTemporaryFile

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen


CELL = 1995
STEPS = 12


def capsule(width):
    pen = TTGlyphPen(None)
    if width:
        bottom, top = 140, 1080
        radius = (top - bottom) // 2
        pen.moveTo((radius, bottom))
        pen.lineTo((width - radius, bottom))
        pen.qCurveTo((width, bottom), (width, bottom + radius))
        pen.qCurveTo((width, top), (width - radius, top))
        pen.lineTo((radius, top))
        pen.qCurveTo((0, top), (0, top - radius))
        pen.qCurveTo((0, bottom), (radius, bottom))
        pen.closePath()
    return pen.glyph()


def polygon(pen, points):
    pen.moveTo(points[0])
    for point in points[1:]:
        pen.lineTo(point)
    pen.closePath()


def disk(pen, x, y, radius):
    pen.moveTo((x, y - radius))
    pen.qCurveTo((x + radius, y - radius), (x + radius, y))
    pen.qCurveTo((x + radius, y + radius), (x, y + radius))
    pen.qCurveTo((x - radius, y + radius), (x - radius, y))
    pen.qCurveTo((x - radius, y - radius), (x, y - radius))
    pen.closePath()


def cloud(pen, *, highlight=False):
    if highlight:
        polygon(pen, [(400, 780), (1850, 780), (1850, 1050), (400, 1050)])
        disk(pen, 550, 1000, 250)
        disk(pen, 1090, 1190, 440)
        disk(pen, 1680, 1040, 300)
    else:
        polygon(pen, [(290, 560), (2030, 560), (2030, 1020), (290, 1020)])
        disk(pen, 530, 910, 350)
        disk(pen, 1090, 1130, 540)
        disk(pen, 1780, 960, 410)


def moon(pen):
    pen.moveTo((1500, 1700))
    pen.qCurveTo((430, 1750), (430, 870))
    pen.qCurveTo((470, 40), (1320, 110))
    pen.qCurveTo((1830, 160), (1990, 650))
    pen.qCurveTo((1450, 430), (1110, 800))
    pen.qCurveTo((770, 1220), (1500, 1700))
    pen.closePath()


def weather_glyph(kind):
    outline = TTGlyphPen(None)
    # Enlarge the drawing within the same font size so weather rows keep their baseline.
    pen = TransformPen(outline, (1.32, 0, 0, 1.32, 0, -288))

    def rectangle(x, y, width, height):
        polygon(pen, [(x, y), (x + width, y), (x + width, y + height), (x, y + height)])

    if kind == "sun":
        disk(pen, 1200, 900, 455)
        for x, y in ((1200, 1690), (1200, 110), (410, 900), (1990, 900),
                     (640, 1460), (1760, 1460), (640, 340), (1760, 340)):
            disk(pen, x, y, 125)
    elif kind in ("cloud", "rain", "snow"):
        cloud(pen)
        if kind == "rain":
            for x in (670, 1230, 1790):
                polygon(pen, [(x - 110, 90), (x + 70, 90), (x + 250, 425), (x + 70, 425)])
        elif kind == "snow":
            for x in (650, 1230, 1810):
                disk(pen, x, 240, 115)
    elif kind == "cloud_highlight":
        cloud(pen, highlight=True)
    elif kind == "partly_sun":
        disk(pen, 785, 1280, 470)
        for x, y in ((785, 1880), (175, 1280), (355, 1710), (1215, 1710)):
            disk(pen, x, y, 90)
    elif kind == "partly_moon":
        moon(TransformPen(pen, (0.78, 0, 0, 0.78, -120, 520)))
    elif kind in ("partly_cloud", "partly_highlight"):
        cloud(TransformPen(pen, (0.76, 0, 0, 0.76, 650, 30)), highlight=kind == "partly_highlight")
    elif kind == "fog":
        for x, y in ((300, 1260), (570, 830), (300, 400)):
            rectangle(x, y, 1580, 180)
    elif kind == "storm":
        polygon(pen, [(1260, 1740), (690, 960), (1100, 960),
                      (880, 120), (1740, 1170), (1250, 1170)])
    elif kind == "moon":
        moon(pen)
    else:
        disk(pen, 1200, 900, 190)
    return outline.glyph()


def main():
    base = 0xE000
    fills = [f"fill{step}" for step in range(STEPS + 1)]
    weather = (
        "sun", "moon", "cloud", "fog", "snow", "storm", "unknown", "rain", "cloud_highlight",
        "partly_sun", "partly_moon", "partly_cloud", "partly_highlight",
    )
    glyphs = {".notdef": capsule(0)}
    glyphs.update({name: capsule(CELL * step) for step, name in enumerate(fills)})
    glyphs.update({name: weather_glyph(name) for name in weather})
    font = FontBuilder(2048, isTTF=True)
    font.setupGlyphOrder(list(glyphs))
    font.setupCharacterMap({
        **{base + i + 1: name for i, name in enumerate(fills)},
        **{base + 32 + i: name for i, name in enumerate(weather)},
    })
    font.setupGlyf(glyphs)
    font.setupHorizontalMetrics({
        ".notdef": (0, 0),
        **{name: (CELL * step, 0) for step, name in enumerate(fills)},
        **{name: (3000, glyphs[name].xMin) for name in weather},
    })
    font.setupHorizontalHeader(ascent=1901, descent=-483)
    font.setupNameTable({
        "familyName": "DeskTelemetry Meter",
        "styleName": "Regular",
        "uniqueFontIdentifier": "DeskTelemetry Meter 1",
        "fullName": "DeskTelemetry Meter",
        "psName": "DeskTelemetryMeter",
    })
    font.setupOS2(sTypoAscender=1556, sTypoDescender=-492, usWinAscent=1901, usWinDescent=483)
    font.setupPost()
    font.font.recalcTimestamp = False
    font.font["head"].created = font.font["head"].modified = 0
    destination = Path(__file__).resolve().parents[1] / "examples/conky/fonts/DeskTelemetryMeter.ttf"
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Replacing the directory entry invalidates Fontconfig's directory cache.
    with NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            font.save(stream)
            stream.close()
            temporary.chmod(0o644)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
