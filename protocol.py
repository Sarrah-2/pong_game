import re
import secrets

NAME_MAX_LENGTH = 20
ROOM_CODE_LENGTH = 4
ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"
NAME_PATTERN = re.compile(r"^[A-Za-z0-9_\- ]{1,%d}$" % NAME_MAX_LENGTH)
ROOM_PATTERN = re.compile(r"^[A-Z]{%d}$" % ROOM_CODE_LENGTH)

INPUT_UP = "up"
INPUT_DOWN = "down"
INPUT_NONE = "none"
INPUT_READY = "ready"
DIRECTIONS = {INPUT_UP: -1, INPUT_DOWN: 1, INPUT_NONE: 0}
INPUTS = frozenset(list(DIRECTIONS) + [INPUT_READY])


def normalize_name(name):
    name = " ".join((name or "").split())
    if not NAME_PATTERN.match(name):
        return None
    return name


def normalize_room(code):
    code = (code or "").strip().upper()
    if not ROOM_PATTERN.match(code):
        return None
    return code


def generate_room_code():
    return "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))
