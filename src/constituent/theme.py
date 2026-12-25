"""Visual styles and native Qt palettes for the phone and desktop."""

from string import Template

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QPalette

DEFAULT_THEME = "hackerman"
PHONE_THEMES = ("hackerman", "green", "catppuccin")


def cache_phone_theme(config, theme, mode):
    # The lock screen cannot read settings from the encrypted workspace.
    settings = QSettings(str(config / "appearance.ini"), QSettings.Format.IniFormat)
    settings.setValue("theme", theme)
    settings.setValue("green_mode", mode)
    settings.sync()


def phone_theme(config, store=None):
    settings = QSettings(str(config / "appearance.ini"), QSettings.Format.IniFormat)
    cached = settings.value("theme", DEFAULT_THEME), settings.value("green_mode", "dark")
    theme, mode = cached
    if store is not None:
        with store.connect() as db:
            theme = store.get_setting("theme", DEFAULT_THEME, db=db)
            mode = store.get_setting("green_mode", "dark", db=db)
        if theme in ("light", "dark"):  # Explicit pre-upgrade choice.
            theme, mode = "green", theme
    if theme not in PHONE_THEMES:
        theme = DEFAULT_THEME
    if mode != "light":
        mode = "dark"
    if store is not None and (theme, mode) != cached:
        cache_phone_theme(config, theme, mode)
    return theme, mode


# Original light and dark styles, shared by Green and the desktop.
GREEN_FIXED = {
    "brand_bg": "#c4b4ff", "brand_mark": "#211244", "highlighted": "#fff",
    "sidebar": "#211932", "nav_text": "#f5efff", "nav_label": "#c5b7d7",
    "nav_meta": "#d2c6e0", "nav_button": "#e8e0f0", "nav_hover": "#392d4e",
    "nav_selected": "#483768", "nav_border": "#655184", "nav_new": "#d6c2fe",
    "nav_outline": "#67567c", "shade": "rgba(0,0,0,135)",
}


# Each pair contains the light and dark values for the same UI role.
GREEN = {
    "canvas": ("#f8f7f3", "#17151d"),
    "text": ("#24232e", "#eeeaf4"),
    "title": ("#211b31", "#faf5ff"),
    "muted": ("#625e6d", "#bcb3cc"),
    "eyebrow": ("#65518b", "#c7a7f0"),
    "surface": ("#fff", "#211d2a"),
    "hero": ("#f0ebfb", "#30243f"),
    "hero_border": ("#e3d9f7", "#4b395f"),
    "top_border": ("#e5e2e9", "#393142"),
    "panel_border": ("#e7e1e8", "#3a3245"),
    "rule": ("#e8e3e9", "#393244"),
    "tab_border": ("#e9e4ed", "#3e344b"),
    "scroll": ("#c8bfd2", "#685c79"),
    "button_border": ("#ddd4e6", "#514460"),
    "panel_hover": ("#f3eefb", "#30263d"),
    "hover": ("#efe8fb", "#362847"),
    "primary": ("#6437a6", "#b895f4"),
    "primary_hover": ("#522b8c", "#cbb0fb"),
    "primary_text": ("#fff", "#231534"),
    "link": ("#6033a2", "#cfadff"),
    "focus": ("#8c61c2", "#c196fa"),
    "disabled_text": ("#83798c", "#a39ab1"),
    "disabled_bg": ("#efedf1", "#2b2634"),
    "field_border": ("#dcd5e3", "#51465e"),
    "selection": ("#6845a0", "#61448a"),
    "selected_tab": ("#59328c", "#e1c8ff"),
    "tab_indicator": ("#7b50b7", "#bb90f2"),
    "row_hover": ("#f8f5fc", "#2a2336"),
    "row_selected": ("#f1eafb", "#3a2c4c"),
    "row_border": ("#dac7f3", "#685183"),
}

STYLE = Template("""
QWidget {background: ${canvas}; color: ${text}; font-family: "Noto Sans"; font-size: 13px;}
QLabel, QTabWidget {background: transparent;}
QLabel#wordmark {font-family: "Noto Serif"; font-size: 23px; font-weight: 650; color: ${highlighted};}
QFrame#sidebar QLabel#brandIcon {border-radius: 11px; background: ${brand_bg}; color: ${brand_mark}; font-size: 22px; font-weight: 800;}
QLabel#heroTitle {font-family: "Noto Serif"; font-size: 37px; font-weight: 650; color: ${title};}
QLabel#billTitle {font-family: "Noto Serif"; font-size: 30px; font-weight: 650; color: ${title};}
QLabel#sectionTitle {font-family: "Noto Serif"; font-size: 22px; font-weight: 600;}
QLabel#eyebrow {color: ${eyebrow}; font-size: 11px; font-weight: 750;}
QLabel#muted {color: ${muted};}
QLabel#smallMuted {color: ${muted}; font-size: 11px;}
QLabel#strong {font-weight: 670;}
QFrame#sidebar {background: ${sidebar};}
QFrame#sidebar QWidget {background: transparent; color: ${nav_text};}
QFrame#sidebar QLabel#navLabel {color: ${nav_label}; font-size: 10px; font-weight: 750;}
QFrame#sidebar QLabel#navMeta {color: ${nav_meta}; font-size: 11px;}
QFrame#sidebar QPushButton {border: 1px solid transparent; color: ${nav_button}; text-align: left; padding: 8px 10px;}
QFrame#sidebar QPushButton:hover {background: ${nav_hover};}
QFrame#sidebar QPushButton:checked {background: ${nav_selected}; color: ${highlighted}; border-color: ${nav_border};}
QFrame#sidebar QPushButton#navNew {color: ${nav_new}; border: 1px dashed ${nav_outline};}
QFrame#sidebar QLineEdit {color: ${highlighted};}
QFrame#topbar {background: ${surface}; border-bottom: 1px solid ${top_border};}
QFrame#hero {background: ${hero}; border: 1px solid ${hero_border}; border-radius: 15px;}
QFrame#rule {background: ${rule}; min-height: 1px; max-height: 1px;}
QFrame#panel {background: ${surface}; border: 1px solid ${panel_border}; border-radius: 13px;}
QFrame#panel QWidget {background: transparent;}
QFrame#panel QScrollBar::handle:vertical {background: ${scroll};}
QFrame#panel QTabWidget::pane {border: none; border-top: 1px solid ${tab_border};}
QFrame#panel QPushButton {background: ${surface};}
QFrame#panel QPushButton:hover {background: ${panel_hover};}
QFrame#panel QPushButton#primary {background: ${primary}; color: ${primary_text}; border-color: ${primary};}
QFrame#panel QPushButton#primary:hover {background: ${primary_hover};}
QFrame#panel QPushButton#link {border: none; color: ${link}; padding: 4px 0; text-align: left;}
QFrame#panel QPushButton#link:hover {background: transparent; text-decoration: underline;}
QPushButton {border: 1px solid ${button_border}; border-radius: 8px; background: ${surface};
  padding: 8px 13px; font-weight: 650; min-height: 17px;}
QPushButton:hover {background: ${hover};}
QPushButton:focus, QLineEdit:focus, QComboBox:focus, QTextEdit:focus {border: 1px solid ${focus};}
QPushButton#primary {background: ${primary}; color: ${primary_text}; border-color: ${primary};}
QPushButton#primary:hover {background: ${primary_hover};}
QPushButton#link {border: none; background: transparent; color: ${link}; padding: 4px 0; text-align: left;}
QPushButton#link:hover {text-decoration: underline;}
QPushButton:disabled {color: ${disabled_text}; background: ${disabled_bg};}
QLineEdit, QComboBox, QTextEdit {background: ${surface}; border: 1px solid ${field_border};
  border-radius: 8px; padding: 8px 10px; selection-background-color: ${selection};}
QComboBox {padding-right: 25px;}
QTabBar::tab {background: transparent; color: ${muted}; padding: 10px 16px; border-bottom: 2px solid transparent;}
QTabBar::tab:selected {color: ${selected_tab}; font-weight: 750; border-bottom-color: ${tab_indicator};}
QListWidget {border: 0; outline: 0; background: transparent;}
QListWidget::item {background: transparent; border: 1px solid transparent; border-radius: 9px;}
QListWidget::item:hover {background: ${row_hover};}
QListWidget::item:selected {background: ${row_selected}; border-color: ${row_border}; color: ${text};}
QScrollArea {border: none; background: transparent;}
QScrollBar:vertical {width: 8px; background: transparent; margin: 2px;}
QScrollBar::handle:vertical {min-height: 28px; border-radius: 3px; background: ${scroll};}
QScrollBar::add-line, QScrollBar::sub-line {height: 0px;}
QDialog {background: ${canvas};}

QFrame#panel QFrame#hero {background: ${hero};}
QFrame#panel QFrame#rule {background: ${rule};}
QFrame#sidebar QPushButton#themeSwitch {border-color: ${nav_outline}; color: ${nav_button};}
QComboBox QAbstractItemView {background: ${surface}; color: ${text};
  border: 1px solid ${field_border}; selection-background-color: ${selection}; selection-color: ${highlighted};}
QToolTip {color: ${text}; background: ${surface}; border: 1px solid ${field_border};}
QLabel[stage] {border-radius: 7px; font-size: 10px; font-weight: 750; padding: 4px 8px;}
""")

LIGHT_BADGES = {
    "Proposed": ("#f0ebf7", "#5f437a"), "In Committee": ("#f7edd3", "#745313"),
    "On Floor": ("#e7edff", "#394c8d"), "Passed": ("#e6ecff", "#344986"),
    "Failed": ("#f7e5e7", "#8b364b"), "Enacted": ("#e3f0e7", "#2c634a"),
}
DARK_BADGES = {
    "Proposed": ("#3b2c4b", "#e1c5f8"), "In Committee": ("#493820", "#f8dca4"),
    "On Floor": ("#293957", "#c9dbff"), "Passed": ("#2d3659", "#cfdaff"),
    "Failed": ("#492935", "#ffc7d0"), "Enacted": ("#263f35", "#b8eaca"),
}


# Omarchy colors.toml values used by the phone. Hackerman's red is intentionally green.
HACKERMAN = {
    "background": "#0B0C16", "lighter_background": "#151828", "darker_background": "#06060c",
    "foreground": "#ddf7ff", "light_foreground": "#b5c5db", "dark_foreground": "#6a6e95",
    "accent": "#82FB9C", "selection": "#1f253a", "muted": "#2d3450",
    "red": "#50f872", "yellow": "#50f7d4", "green": "#4fe88f",
    "cyan": "#7cf8f7", "blue": "#829dd4", "magenta": "#86a7df",
}
CATPPUCCIN = {
    "background": "#1e1e2e", "lighter_background": "#313244", "darker_background": "#101019",
    "foreground": "#cdd6f4", "light_foreground": "#bac2de", "dark_foreground": "#6c7086",
    "accent": "#89b4fa", "selection": "#45475a", "muted": "#585b70",
    "red": "#f38ba8", "yellow": "#f9e2af", "green": "#a6e3a1",
    "cyan": "#94e2d5", "blue": "#89b4fa", "magenta": "#f5c2e7", "icon_mark": "#cba6f7",
}


def theme_colors(theme, mode):
    if theme == "green":
        dark = mode == "dark"
        colors = {name: pair[dark] for name, pair in GREEN.items()}
        return colors | GREEN_FIXED, DARK_BADGES if dark else LIGHT_BADGES

    p = CATPPUCCIN if theme == "catppuccin" else HACKERMAN
    surface, deep = p["lighter_background"], p["darker_background"]
    text, secondary = p["foreground"], p["light_foreground"]
    accent, selected, border = p["accent"], p["selection"], p["muted"]
    r, g, b, _ = QColor(deep).getRgb()
    colors = {
        "canvas": p["background"], "text": text, "title": text, "muted": secondary,
        "eyebrow": accent, "surface": surface, "hero": selected, "hero_border": border,
        "top_border": border, "panel_border": border, "rule": border, "tab_border": border,
        "scroll": p["dark_foreground"], "button_border": border, "panel_hover": selected,
        "hover": selected, "primary": accent, "primary_hover": p["cyan"], "primary_text": deep,
        "link": p["cyan"], "focus": accent, "disabled_text": p["dark_foreground"],
        "disabled_bg": surface, "field_border": border, "selection": selected,
        "selected_tab": accent, "tab_indicator": accent, "row_hover": surface,
        "row_selected": selected, "row_border": accent, "highlighted": text,
        "brand_bg": deep, "brand_mark": p.get("icon_mark", accent),
        "sidebar": deep, "nav_text": text, "nav_label": accent, "nav_meta": secondary,
        "nav_button": text, "nav_hover": surface, "nav_selected": selected,
        "nav_border": accent, "nav_new": accent, "nav_outline": border,
        "shade": f"rgba({r},{g},{b},135)",
    }
    badges = {
        "Proposed": (deep, p["magenta"]), "In Committee": (deep, p["yellow"]),
        "On Floor": (deep, p["blue"]), "Passed": (deep, p["cyan"]),
        "Failed": (deep, p["red"]), "Enacted": (deep, p["green"]),
    }
    return colors, badges


def apply_theme(app, theme, mode="dark", *, mobile=False):
    colors, badges = theme_colors(theme, mode)
    role = QPalette.ColorRole
    palette = QPalette()
    for palette_role, color in {
        role.Window: colors["canvas"], role.WindowText: colors["text"],
        role.Base: colors["surface"], role.AlternateBase: colors["row_hover"],
        role.Text: colors["text"], role.PlaceholderText: colors["muted"],
        role.Button: colors["surface"], role.ButtonText: colors["text"],
        role.ToolTipBase: colors["surface"], role.ToolTipText: colors["text"],
        role.BrightText: colors["title"], role.Link: colors["link"],
        role.Highlight: colors["selection"], role.HighlightedText: colors["highlighted"],
    }.items():
        palette.setColor(palette_role, QColor(color))
    for palette_role in (role.Text, role.WindowText, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, palette_role, QColor(colors["disabled_text"]))
    if theme != "green":
        for palette_role, color in {
            role.Accent: colors["primary"], role.LinkVisited: colors["link"],
            role.Light: colors["scroll"], role.Midlight: colors["button_border"],
            role.Mid: colors["selection"], role.Dark: colors["canvas"], role.Shadow: colors["sidebar"],
        }.items():
            palette.setColor(palette_role, QColor(color))
    app.setPalette(palette)
    rules = [
        f'QFrame#panel QLabel[stage="{stage}"] {{ background-color: {background}; color: {text}; }}'
        for stage, (background, text) in badges.items()
    ]
    if theme != "green":
        rules.append(Template("""
QProgressBar {background: ${surface}; border: none;}
QProgressBar::chunk {background: ${primary};}
""").substitute(colors))
    if mobile:
        rules.append(Template("""
QWidget {font-family: Roboto, sans-serif; font-size: 16px;}
QLabel#appTitle {font-size: 20px; font-weight: 700;}
QLabel#heroTitle, QLabel#billTitle {font-family: Roboto, sans-serif; font-size: 24px; font-weight: 700;}
QLabel#sectionTitle {font-family: Roboto, sans-serif; font-size: 20px;}
QLabel#eyebrow, QLabel#smallMuted, QLabel[stage] {font-size: 13px;}
QPushButton, QFrame#panel QPushButton#link, QPushButton#link {min-height: 46px; padding: 0 10px;}
QLineEdit, QComboBox {min-height: 44px; padding: 1px 10px;}
QComboBox QAbstractItemView::item, QCheckBox {min-height: 46px;}
QCheckBox#rememberSession {min-height: 56px; spacing: 12px; font-size: 17px;}
QCheckBox#rememberSession::indicator {width: 30px; height: 30px;}
QTabBar::tab {min-height: 46px; padding: 0 8px;}
QFrame#sidebar QPushButton {min-height: 48px; padding: 0 12px; font-size: 17px;}
QFrame#sidebar QLabel#navLabel {font-size: 13px;}
QPushButton#drawerShade {background: ${shade}; border: none; border-radius: 0;}
QPushButton#refreshStatus {color: ${link}; background: ${surface}; font-size: 14px;
    border: none; border-radius: 0; border-bottom: 1px solid ${rule}; text-align: left; padding-left: 14px;}
QFrame#panel {border-radius: 10px;}
""").substitute(colors))
    app.setStyleSheet(STYLE.substitute(colors) + "\n".join(rules))
    return colors
