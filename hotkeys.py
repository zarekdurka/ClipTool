"""Горячие клавиши: разбор строки из config.json, имена клавиш, проверки.

Формат строки в конфиге: модификаторы и клавиша через "+", например
"alt+`", "ctrl+shift+f9", "alt+vk:192". Для обычных клавиш (буквы, цифры, F1-F24, Ё)
пишется читаемое имя, для всех остальных - "vk:<код клавиши Windows>".
Старые конфиги ("alt+`", "alt+f9", "ctrl+a") читаются как раньше.
"""
import ctypes
import re

MOD_BITS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
MOD_ORDER = ("ctrl", "alt", "shift")

VK_OEM_3 = 0xC0  # клавиша Ё / ` (физически одна и та же в любой раскладке)

# Клавиши, которые не печатают символов: их безопасно вешать без Ctrl/Alt/Shift.
# Для остальных (буквы, цифры, пробел...) без модификатора клавиша перестала бы
# печататься во всех программах, поэтому перед этим спрашиваем подтверждение.
SAFE_ALONE = (set(range(0x70, 0x88))  # F1-F24
              | {0x13, 0x91, 0x2C, 0x2D}  # Pause, Scroll Lock, Print Screen, Insert
              | set(range(0xA6, 0xB8)))  # браузерные и медиа-клавиши

# Эти клавиши при «нажми клавишу» не принимаются как основная клавиша.
CAPTURE_SKIP = ({0x10, 0x11, 0x12, 0x5B, 0x5C, 0x5D, 0xE5, 0xE7, 0xFF}
                | set(range(0xA0, 0xA6)))  # Shift/Ctrl/Alt, Win, меню, IME
CAPTURE_CANCEL = 0x1B  # Esc

_NAMES = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x14: "Caps Lock",
    0x20: "Пробел", 0x21: "Page Up", 0x22: "Page Down", 0x23: "End", 0x24: "Home",
    0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓", 0x2C: "Print Screen",
    0x2D: "Insert", 0x2E: "Delete", 0x6A: "Num *", 0x6B: "Num +", 0x6C: "Num ,",
    0x6D: "Num -", 0x6E: "Num .", 0x6F: "Num /", 0x90: "Num Lock", 0x91: "Scroll Lock",
    0xA6: "Браузер: назад", 0xA7: "Браузер: вперёд", 0xAD: "Mute", 0xAE: "Громкость -",
    0xAF: "Громкость +", 0xB0: "Следующий трек", 0xB1: "Предыдущий трек",
    0xB2: "Стоп", 0xB3: "Плей/пауза",
    VK_OEM_3: "Ё ( ` )",
}
_NAMES.update({0x60 + i: f"Num {i}" for i in range(10)})
_NAMES.update({0x70 + i: f"F{i + 1}" for i in range(24)})


def vk_name(vk):
    """Понятное имя клавиши по её коду."""
    if vk in _NAMES:
        return _NAMES[vk]
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    try:  # имя из раскладки Windows (знаки препинания и т.п.)
        user32 = ctypes.windll.user32
        scan = user32.MapVirtualKeyW(vk, 0)
        buf = ctypes.create_unicode_buffer(64)
        if scan and ctypes.windll.user32.GetKeyNameTextW(scan << 16, buf, 64):
            return buf.value.upper() if len(buf.value) == 1 else buf.value
    except Exception:
        pass
    return f"клавиша {vk}"


def parse_hotkey(text):
    """'alt+f9' -> (маска модификаторов, код клавиши). ValueError, если не поняли."""
    mods, vk = 0, None
    for part in [p.strip().lower() for p in str(text).split("+")]:
        if not part:
            continue
        if part in MOD_BITS:
            mods |= MOD_BITS[part]
        elif part in ("`", "ё", "~"):
            vk = VK_OEM_3
        elif re.fullmatch(r"vk:\d{1,3}", part):
            vk = int(part[3:])
        elif re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", part):
            vk = 0x70 + int(part[1:]) - 1
        elif len(part) == 1 and part.isalnum() and part.isascii():
            vk = ord(part.upper())
    if vk is None or not 1 <= vk <= 254:
        raise ValueError(f"не понял хоткей: {text}")
    return mods, vk


def make_hotkey(mod_names, vk):
    """Строка для config.json по списку модификаторов и коду клавиши."""
    mods = [m for m in MOD_ORDER if m in mod_names]
    if vk == VK_OEM_3:
        key = "`"
    elif 0x70 <= vk <= 0x87:
        key = f"f{vk - 0x70 + 1}"
    elif 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        key = chr(vk).lower()
    else:
        key = f"vk:{vk}"
    return "+".join(mods + [key])


def split_hotkey(text):
    """'ctrl+alt+f9' -> (['ctrl', 'alt'], 0x78). Пустая строка -> ([], None)."""
    if not str(text or "").strip():
        return [], None
    mods, vk = parse_hotkey(text)
    return [m for m in MOD_ORDER if MOD_BITS[m] & mods], vk


def describe(text):
    """Строка для людей: 'Alt + F9'. Пустой хоткей -> 'не назначена'."""
    names, vk = split_hotkey(text)
    if vk is None:
        return "не назначена"
    return " + ".join([m.capitalize() for m in names] + [vk_name(vk)])


def needs_modifier(vk):
    """True, если без Ctrl/Alt/Shift эта клавиша перестанет работать в других программах."""
    return vk not in SAFE_ALONE


def pressed_modifiers():
    """Какие из Ctrl/Alt/Shift зажаты прямо сейчас (для режима «нажми клавишу»)."""
    user32 = ctypes.windll.user32
    held = []
    for name, vk in (("ctrl", 0x11), ("alt", 0x12), ("shift", 0x10)):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            held.append(name)
    return held


def poll_pressed_key():
    """Код первой зажатой клавиши (не модификатор и не мышь) или None.

    Esc возвращается как CAPTURE_CANCEL, чтобы окно могло отменить выбор."""
    user32 = ctypes.windll.user32
    if user32.GetAsyncKeyState(CAPTURE_CANCEL) & 0x8000:
        return CAPTURE_CANCEL
    for vk in range(0x08, 0xFF):
        if vk in CAPTURE_SKIP:
            continue
        if user32.GetAsyncKeyState(vk) & 0x8000:
            return vk
    return None
