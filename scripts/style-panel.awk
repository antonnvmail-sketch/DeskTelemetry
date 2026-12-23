BEGIN {
    body = sprintf("${font DejaVu Sans Mono:size=%d}", body_size)
    clock = sprintf("${font DejaVu Sans:style=Bold:size=%d}", body_size + 10)
    date_font = sprintf("${font DejaVu Sans:size=%d}", body_size + 2)
    section = sprintf("${font DejaVu Sans:style=Bold:size=%d}", body_size)
    meters = sprintf("${font DeskTelemetry Meter:size=%d}", body_size)
    split("            ", bars, " ")
    dpi = ENVIRON["DESKTELEMETRY_DPI"] + 0
    if (dpi <= 0) dpi = 96
    cell_width = body_size * dpi * 1995 / (72 * 2048)
    mono_width = int(body_size * dpi * 1233 / (72 * 2048) + 0.5)
    padding = ENVIRON["DESKTELEMETRY_PADDING"]
    if (padding == "") padding = 12
    meter_value_column = sprintf("${goto %d}", padding + 2 + 29 * mono_width)
    weather_column = sprintf("${goto %d}", int((body_size + 14) * dpi / 96 + 19.5))
    cloud_rewind = sprintf("${goto %d}", padding + 2)
    weather_today_end = padding + 2 + 24 * mono_width
    weather_tomorrow_end = padding + 2 + 33 * mono_width
    weather_split = padding + 2 + 25 * mono_width
    weather_divider = sprintf("${goto %d}${color}┃", weather_split)
    weather_glyph["☀"] = ""
    weather_glyph["☾"] = ""
    weather_glyph["☁"] = ""
    weather_glyph["≋"] = ""
    weather_glyph["❄"] = ""
    weather_glyph["ϟ"] = ""
    weather_glyph["·"] = weather_glyph["○"] = ""
    weather_glyph["☂"] = ""
    weather_glyph["◑"] = ""
    weather_glyph["◒"] = ""
}

function weather_values(today_value, tomorrow_value, today_chars, tomorrow_chars,    tomorrow_size, tomorrow_width) {
    tomorrow_size = body_size
    tomorrow_width = mono_width
    while (tomorrow_width * tomorrow_chars > weather_tomorrow_end - weather_split - mono_width - 3 && tomorrow_size > 1) {
        tomorrow_size--
        tomorrow_width = int(tomorrow_size * dpi * 1233 / (72 * 2048) + 0.5)
    }
    return sprintf("${goto %d}%s%s${goto %d}${font DejaVu Sans Mono:size=%d}%s%s",
        weather_today_end - today_chars * mono_width, today_value, weather_divider,
        weather_tomorrow_end - tomorrow_chars * tomorrow_width, tomorrow_size, tomorrow_value, body)
}

{
    # Snapshot text is data. Only the tokens emitted below are interpreted by Conky.
    gsub(/\$/, "＄")
}

/^[0-9][0-9]:[0-9][0-9]:[0-9][0-9] +[0-9]/ {
    date = substr($0, 9)
    sub(/^ +/, "", date)
    print clock substr($0, 1, 5) "${offset 12}" date_font date body
    next
}

/^@section:(system|weather|syncthing|servers)\t/ {
    in_weather = $0 ~ /^@section:weather\t/
    sub(/^[^\t]*\t/, "")
    print "${voffset 4}${color1}" section $0 body "${color}"
    next
}

/^@sync:[a-f0-9]+\t/ {
    sub(/^[^\t]*\t/, "")
    sub(/\[Sync\]$/, sprintf("${goto %d}${color1}[Sync]${color}", padding + 2 + 27 * mono_width))
}

/^◌ / {
    sub(/^◌ /, "${color7}○${color} ")
    print
    next
}

/^(CPU|RAM|Disk) +/ {
    fill = $1 == "CPU" ? "${color2}" : ($1 == "RAM" ? "${color3}" : "${color4}")
    if (ENVIRON["DESKTELEMETRY_ROUNDED_BARS"] == "1" && match($0, /[0-9]+%$/)) {
        percent = substr($0, RSTART)
        if (ENVIRON["DESKTELEMETRY_BAR_STYLE"] == "portable") {
            # Use ordinary monospace cells without overprinting or negative offsets.
            n = int((percent + 0) * 20 / 100 + 0.5)
            # Center a three-eighths block on the numerals, then restore baseline.
            lift = int(body_size * dpi / 72 * 0.37 + 0.5)
            meter = sprintf("${voffset -%d}", lift) fill
            for (i = 0; i < 20; ++i)
                meter = meter (i == n ? "${color0}" : "") "▃"
            print sprintf("%-8s", $1) body meter sprintf("${voffset %d}", lift) "${color}" meter_value_column sprintf("%4s", percent)
            next
        }
        label = substr($0, 1, RSTART - 1)
        steps = gsub(/▃/, "", label)
        meter = "${color0}" bars[13]
        if (steps > 0) {
            rewind = sprintf("${offset -%d}", int(12 * cell_width + 0.5))
            meter = meter rewind fill bars[steps + 1]
        }
        print sprintf("%-8s", $1) meters meter body "${color}" meter_value_column sprintf("%4s", percent)
        next
    }
    gsub(/▃/, fill "▃${color}")
    gsub(/▂/, "${color0}▂${color}")
    print
    next
}

in_weather {
    gap = index($0, " ")
    icon = substr($0, 1, gap - 1)
    if (icon in weather_glyph) {
        text = substr($0, gap + 1)
        values = ""
        if (match(text, / +-?[0-9]+°[CF]│/)) {
            name = substr(text, 1, RSTART - 1)
            today_value = substr(text, RSTART, RLENGTH - length("│"))
            tomorrow_value = substr(text, RSTART + RLENGTH)
            sub(/^ +/, "", today_value)
            sub(/^ +/, "", tomorrow_value)
            values = weather_values(today_value, tomorrow_value,
                length(today_value) - length("°C") + 2, length(tomorrow_value) - length("°C") + 2)
            text = name
        }
        color = icon == "○" ? "${color5}" : "${color6}"
        if (icon == "☀" || icon == "◑") color = "${color4}"
        if (icon == "☾" || icon == "◒") color = "${color7}"
        if (ENVIRON["DESKTELEMETRY_ROUNDED_BARS"] == "1") {
            cloud = icon == "☁" || icon == "☂" || icon == "❄"
            layers = cloud ? cloud_rewind "${color7}" : ""
            if (icon == "◑" || icon == "◒") {
                layers = cloud_rewind "${color6}" cloud_rewind "${color7}"
            }
            print color meters weather_glyph[icon] layers body weather_column "${color}" text values
        } else {
            print color icon weather_column "${color}" text values
        }
        next
    }
}

in_weather && /^ +Сегодня│ +Завтра$/ {
    print weather_values("Сегодня", "Завтра", 7, 6)
    next
}

in_weather && /^ +Today│ +Tomorrow$/ {
    print weather_values("Today", "Tomorrow", 5, 8)
    next
}



/^● / {
    sub(/^● /, "${color2}●${color} ")
    sub(/ (ONLINE|В СЕТИ) /, "${color2}&${color}")
    print
    next
}

/^○ / {
    sub(/^○ /, "${color5}○${color} ")
    print
    next
}

/^◐ / {
    sub(/^◐ /, "${color4}◐${color} ")
    sub(/ (STALE|УСТАР[.]) /, "${color4}&${color}")
    print
    next
}

{ print }
