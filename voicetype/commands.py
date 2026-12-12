"""Recognises phrases you say on their own as commands ("select that",
"press control c", "spell alpha bravo"). Anything that isn't a command is
dictated as normal text.
"""

import re
import sys
from dataclasses import dataclass, field

NUMBERS = {"a": 1, "one": 1, "once": 1, "two": 2, "twice": 2, "to": 2, "too": 2, "three": 3, "thrice": 3,
           "four": 4, "for": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}

NATO = {"alpha": "a", "alfa": "a", "bravo": "b", "charlie": "c", "delta": "d", "echo": "e", "foxtrot": "f",
        "golf": "g", "hotel": "h", "india": "i", "juliet": "j", "juliett": "j", "kilo": "k", "lima": "l",
        "mike": "m", "november": "n", "oscar": "o", "papa": "p", "quebec": "q", "romeo": "r", "sierra": "s",
        "tango": "t", "uniform": "u", "victor": "v", "whiskey": "w", "whisky": "w", "xray": "x",
        "yankee": "y", "zulu": "z"}

# How Whisper tends to write single spoken letters
SOUNDALIKE = {"ay": "a", "bee": "b", "be": "b", "see": "c", "sea": "c", "dee": "d", "ee": "e", "ef": "f",
              "eff": "f", "gee": "g", "aitch": "h", "eye": "i", "jay": "j", "kay": "k", "el": "l", "ell": "l",
              "em": "m", "en": "n", "oh": "o", "pee": "p", "queue": "q", "cue": "q", "are": "r", "ar": "r",
              "es": "s", "ess": "s", "tea": "t", "tee": "t", "you": "u", "vee": "v", "ex": "x", "why": "y",
              "zee": "z", "zed": "z"}

KEYS = {"enter": "enter", "return": "enter", "tab": "tab", "escape": "esc", "esc": "esc",
        "backspace": "backspace", "back space": "backspace", "delete": "delete", "space": "space",
        "space bar": "space", "spacebar": "space", "home": "home", "end": "end", "page up": "page_up",
        "page down": "page_down", "up": "up", "down": "down", "left": "left", "right": "right",
        "insert": "insert", "up arrow": "up", "down arrow": "down", "left arrow": "left",
        "right arrow": "right", "arrow up": "up", "arrow down": "down", "arrow left": "left",
        "arrow right": "right", "period": ".", "dot": ".", "comma": ",", "slash": "/", "minus": "-",
        "plus": "+", "equals": "=", "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
        "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
NON_MODIFIED_SYMBOLS = {".", ",", "/", "-", "+", "="}  # "press comma" alone is punctuation, not a key

MODIFIERS = {"control": "ctrl", "ctrl": "ctrl", "shift": "shift", "alt": "alt", "option": "alt",
             "command": "cmd", "cmd": "cmd", "windows": "cmd", "win": "cmd", "super": "cmd", "meta": "cmd"}

SITES = {
    "google": "https://www.google.com", "youtube": "https://www.youtube.com", "gmail": "https://mail.google.com",
    "google docs": "https://docs.google.com", "new doc": "https://docs.new", "new google doc": "https://docs.new",
    "google drive": "https://drive.google.com", "google maps": "https://maps.google.com",
    "maps": "https://maps.google.com", "google calendar": "https://calendar.google.com",
    "calendar": "https://calendar.google.com", "amazon": "https://www.amazon.com",
    "wikipedia": "https://www.wikipedia.org", "whatsapp web": "https://web.whatsapp.com",
    "chatgpt": "https://chatgpt.com", "chat gpt": "https://chatgpt.com", "linkedin": "https://www.linkedin.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "netflix": "https://www.netflix.com", "twitter": "https://x.com", "reddit": "https://www.reddit.com",
    "outlook web": "https://outlook.live.com", "google translate": "https://translate.google.com",
}
APPS = {"word", "microsoft word", "excel", "microsoft excel", "powerpoint", "power point", "outlook",
        "microsoft outlook", "notepad", "whatsapp", "calculator", "teams", "microsoft teams"}
TLDS = r"com|org|net|io|ai|app|dev|edu|gov|co dot uk|co|uk|ca|de|fr|us|me|tv|info|ng|za|in|au"


@dataclass
class Command:
    action: str
    arg: object = None
    count: int = 1
    extra: dict = field(default_factory=dict)


def normalize(raw):
    s = raw.lower().replace("+", " ").replace("-", " ").replace("’", "'")
    s = re.sub(r"[^\w\s']", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def count_of(word):
    if not word:
        return 1
    word = word.strip()
    if word.isdigit():
        return max(1, min(int(word), 100))
    return NUMBERS.get(word)


def primary(mac):
    return "cmd" if mac else "ctrl"


def shortcuts(mac):
    p = primary(mac)
    return {
        "undo": ((p,), "z"), "redo": ((p, "shift"), "z") if mac else ((p,), "y"),
        "copy": ((p,), "c"), "paste": ((p,), "v"), "cut": ((p,), "x"), "select all": ((p,), "a"),
        "print": ((p,), "p"), "new tab": ((p,), "t"), "close tab": ((p,), "w"), "save": ((p,), "s"),
        "find": ((p,), "f"), "new window": ((p,), "n"), "bold": ((p,), "b"), "italic": ((p,), "i"),
        "underline": ((p,), "u"),
    }


def resolve_key(words):
    words = words.strip()
    if words in KEYS:
        return KEYS[words]
    m = re.fullmatch(r"f ?(\d{1,2})", words)
    if m and 1 <= int(m.group(1)) <= 20:
        return f"f{m.group(1)}"
    if len(words) == 1 and words.isalnum():
        return words
    if words in NATO:
        return NATO[words]
    if words in SOUNDALIKE:
        return SOUNDALIKE[words]
    return None


def site_url(words):
    if words in SITES:
        return SITES[words]
    m = re.fullmatch(rf"([a-z0-9 ]+?) dot ({TLDS})", words)
    if m:
        name = m.group(1).replace(" dot ", ".").replace(" ", "")
        return f"https://{name}.{m.group(2).replace(' dot ', '.')}"
    return None


def _press(words, mac):
    m = re.fullmatch(r"(.+?) (?:(\w+) times?|(twice|thrice))", words)
    count = 1
    if m and count_of(m.group(2) or m.group(3)):
        words, count = m.group(1), count_of(m.group(2) or m.group(3))

    if words in ("emoji", "emojis", "emoji picker", "emoji panel"):
        return Command("emoji")
    if words in ("settings", "preferences"):
        return Command("ui", "settings")
    if words in ("help", "learn", "commands"):
        return Command("ui", "help")
    sc = shortcuts(mac)
    if words in sc:
        return Command("keys", sc[words], count)

    tokens = words.split()
    mods = []
    while tokens and tokens[0] in MODIFIERS:
        mod = MODIFIERS[tokens.pop(0)]
        if mod not in mods:
            mods.append(mod)
    key = resolve_key(" ".join(tokens)) if tokens else None
    if key and (mods or key not in NON_MODIFIED_SYMBOLS):
        return Command("keys", (tuple(mods), key), count)

    if words in APPS:
        return Command("launch", words.replace("microsoft ", "").replace("power point", "powerpoint"))
    url = site_url(words)
    if url:
        return Command("open_url", url)
    return None


def spell(words):
    out = []
    upper = False
    tokens = words.replace("x ray", "xray").split()
    for tok in tokens:
        if tok in ("capital", "cap", "uppercase", "upper", "big"):
            upper = True
            continue
        if tok == "space":
            out.append(" ")
        elif tok in ("dash", "hyphen"):
            out.append("-")
        elif tok in ("dot", "period", "point"):
            out.append(".")
        elif tok == "underscore":
            out.append("_")
        else:
            ch = tok if (len(tok) == 1 or tok.isdigit()) else NATO.get(tok) or SOUNDALIKE.get(tok) or tok
            out.append(ch.upper() if upper else ch)
        upper = False
    return "".join(out)


def _caps_words(style, words):
    if style in ("all caps",):
        return words.upper()
    if style in ("lowercase", "lower case"):
        return words.lower()
    return " ".join(w[:1].upper() + w[1:] for w in words.split())


_TRANSFORM = {"uppercase": "upper", "upper case": "upper", "all caps": "upper", "lowercase": "lower",
              "lower case": "lower", "capitalize": "capitalize", "capitalise": "capitalize",
              "cap": "capitalize", "title case": "title"}
_FORMAT = {"bold": "bold", "unbold": "bold", "un bold": "bold", "italicize": "italic", "italicise": "italic",
           "italic": "italic", "unitalicize": "italic", "underline": "underline", "un underline": "underline"}


def parse(raw, mac=None):
    """Return a Command if the whole phrase is a command, else None."""
    mac = sys.platform == "darwin" if mac is None else mac
    s = normalize(raw)
    if not s or len(s.split()) > 9:
        return None
    fm = lambda p: re.fullmatch(p, s)  # noqa: E731

    if m := fm(r"(?:s?cratch|scrap|scratched|delete|remove) (?:that|this)(?: (\w+)(?: times?)?)?"):
        n = count_of(m.group(1))
        return Command("scratch", count=n) if n else None
    # Kiswahili and Sheng
    if fm(r"futa (?:hiyo|hio|hii|hizo|hiyo yote)"):
        return Command("scratch", count=1)
    if fm(r"(?:acha|wacha|simamisha) kusikiliza"):
        return Command("ui", "stop")
    # "send it": in chat apps on a computer, Enter sends
    if fm(r"(?:press |hit )?send(?: it| that| this| message| the message)?|(?:tuma|sendi|send)(?: tu)?(?: hiyo| hio| hii| ujumbe| message| msg| sasa| basi)?|ipeleke|peleka hiyo"):
        return Command("keys", ((), "enter"))
    if fm(r"restore (?:that|this)"):
        return Command("restore")
    if fm(r"undo (?:that|this|dictation)"):
        return Command("undo")
    if fm(r"redo (?:that|this)"):
        return Command("keys", shortcuts(mac)["redo"])
    if fm(r"select (?:that|this)"):
        return Command("select_last")
    if m := fm(r"select (?:the )?(?:(previous|last) )?(sentence|paragraph)"):
        return Command("select_unit", m.group(2), extra={"previous": bool(m.group(1))})
    if m := fm(r"(select|delete) (?:the |this )?line"):
        return Command(m.group(1) + "_line")
    if fm(r"select all|select everything"):
        return Command("keys", shortcuts(mac)["select all"])
    if m := fm(r"(uppercase|upper case|lowercase|lower case|capitali[sz]e|all caps|title case|cap) (?:that|this)"):
        return Command("transform", _TRANSFORM[m.group(1).replace("capitalise", "capitalize")])
    if m := fm(r"(bold|un ?bold|italici[sz]e|italic|unitalici[sz]e|underline|un ?underline) (?:that|this)"):
        return Command("format", _FORMAT[m.group(1)])
    if m := fm(r"(?:(press|enable|disable|turn on|turn off|toggle) )?(caps|title) lock(?: (on|off))?"):
        verb, which, state = m.groups()
        state = state or {"enable": "on", "turn on": "on", "disable": "off", "turn off": "off"}.get(verb, "toggle")
        return Command("mode", which, extra={"state": state})
    if m := fm(r"delete (?:the )?(?:last|previous) (?:(\w+) )?words?"):
        n = count_of(m.group(1))
        return Command("delete_words", count=n) if n else None
    if m := fm(r"(?:press )?backspace(?: (\w+)(?: times?)?)?"):
        n = count_of(m.group(1))
        return Command("keys", ((), "backspace"), n) if n else None
    if m := fm(r"(?:press|add|insert) (?:a )?space(?: (\w+)(?: times?)?)?"):
        n = count_of(m.group(1))
        return Command("raw", " " * n) if n else None
    if fm(r"stop (?:listening|dictation|dictating|recording)"):
        return Command("ui", "stop")
    if fm(r"pause (?:listening|dictation|dictating|recording)"):
        return Command("ui", "pause")
    if fm(r"(?:press |open |show )(?:help|learn|the commands|commands|voice commands)|what can i say"):
        return Command("ui", "help")
    if fm(r"(?:press |open |show )settings"):
        return Command("ui", "settings")
    if fm(r"(?:open|show|edit) (?:my |the )?(?:personal )?(?:dictionary|vocabulary|word list)"):
        return Command("ui", "dictionary")
    if m := fm(r"add (.+?) to (?:my |the )?(?:personal )?(?:dictionary|vocabulary|word list)"):
        if m.group(1) in ("that", "this", "it", "the selection", "selection"):
            return Command("dict_add")
        # keep the spelling and capitals Whisper heard ("add McAllister to my dictionary")
        orig = re.search(r"(?i)\badd\s+(.+?)\s+to\s+(?:my\s+|the\s+)?(?:personal\s+)?(?:dictionary|vocabulary|word\s+list)", raw)
        return Command("dict_add", orig.group(1).strip(" ,.\"'“”") if orig else m.group(1))
    if m := fm(r"spell(?: out)? (.+)"):
        return Command("spell", spell(m.group(1)))
    if m := fm(r"(uppercase|upper case|capitali[sz]e|lowercase|lower case|all caps) ((?:[\w']+ ?){1,4})"):
        return Command("raw_text", _caps_words(m.group(1), m.group(2).strip()))
    if m := fm(r"(select|bold|italici[sz]e|underline) (.+)"):
        return Command("phrase", m.group(2), extra={"op": _FORMAT.get(m.group(1), "select")})
    if m := fm(r"(?:press|hit) (.+)"):
        return _press(m.group(1), mac)
    if m := fm(r"(?:open|launch|go to) (.+)"):
        words = m.group(1)
        if words in APPS:
            return Command("launch", words.replace("microsoft ", "").replace("power point", "powerpoint"))
        url = site_url(words)
        return Command("open_url", url) if url else None
    return None


# What the in-app "Voice commands" window shows. (phrase, what it does)
HELP = [
    ("Writing", [
        ("new line  ·  new paragraph", "line break / blank line"),
        ("send it  ·  send message", "presses Enter, which sends in WhatsApp, Teams, Slack and most chat apps"),
        ("press enter  ·  press tab", "presses the key"),
        ("spell b o b  ·  spell bravo oscar bravo", "types letters exactly: “bob”. Say “capital” before a letter for A–Z"),
        ("uppercase john  ·  all caps nasa  ·  lowercase Apple", "types one word in that case"),
        ("caps lock on / off", "WRITES EVERYTHING IN CAPITALS until you turn it off"),
        ("title lock on / off", "Capitalises Every Word until you turn it off"),
        ("add space", "one space"),
    ]),
    ("Punctuation and symbols", [
        ("question mark  ·  exclamation mark  ·  semicolon  ·  press colon", "?  !  ;  :"),
        ("open quote … close quote", "“ ” (also open/close single quote)"),
        ("open paren … close paren", "( )  also bracket [ ], brace { }, angle bracket < >"),
        ("em dash  ·  press hyphen  ·  underscore", "—  -  _"),
        ("forward slash  ·  back slash  ·  press pipe", "/  \\  |"),
        ("at sign  ·  hash symbol  ·  dollar sign  ·  percent sign", "@  #  $  %"),
        ("ampersand  ·  plus sign  ·  equals sign  ·  press asterisk", "&  +  =  *"),
        ("press tilde  ·  press caret  ·  apostrophe  ·  ellipsis", "~  ^  '  ..."),
        ("comma  ·  period  ·  colon  ·  dash  ·  hashtag  ·  dot",
         "plain words like these work when “say punctuation” is on in Settings"),
        ("2 plus 2 equals 4  ·  6 times 7  ·  10 divided by 2", "maths between numbers, also needs “say punctuation”"),
    ]),
    ("Kiswahili na Sheng", [
        ("tuma  ·  tuma hiyo  ·  sendi  ·  send hio", "sends, like “send it”"),
        ("futa hiyo  ·  futa hio", "removes what you just said, like “scratch that”"),
        ("mstari mpya  ·  aya mpya", "new line / new paragraph"),
        ("alama ya kuuliza  ·  alama ya mshangao", "?  !"),
        ("nukta  ·  koma", ". ,  when “say punctuation” is on"),
        ("acha kusikiliza", "stops listening"),
    ]),
    ("Fixing mistakes", [
        ("scratch that  ·  delete that", "removes what you just said, or the selected text"),
        ("scratch that twice", "removes the last two phrases"),
        ("restore that", "puts back what you last scratched"),
        ("undo that", "reverses VoiceType's last change"),
        ("delete last word  ·  delete last 3 words", "removes words before the cursor"),
        ("backspace  ·  backspace 5 times", "presses Backspace"),
        ("delete line  ·  select line", "the line the cursor is on"),
    ]),
    ("Selecting and formatting", [
        ("select that", "selects what you just said"),
        ("select sentence  ·  select previous sentence", "say it again to keep going back"),
        ("select paragraph  ·  select previous paragraph", ""),
        ("select quarterly report", "selects those words. Then just talk to replace them"),
        ("bold that  ·  italicize that  ·  underline that  ·  unbold that", "formats the selection or what you just said"),
        ("bold quarterly report", "finds and formats those words"),
        ("uppercase that  ·  lowercase that  ·  capitalize that", "changes case"),
        ("select all", ""),
    ]),
    ("Keys and shortcuts", [
        ("press copy · paste · cut · undo · redo · save · find · print · new tab", "common shortcuts"),
        ("press control shift t  ·  press alt f4  ·  press command c", "any key combination"),
        ("press escape · home · end · page up · page down · left · up", "single keys"),
        ("press control backspace  ·  press control left", "word-by-word editing"),
        ("press emoji", "opens the emoji picker (Windows and Mac)"),
    ]),
    ("Apps, websites and VoiceType", [
        ("open google · youtube · gmail · google docs · new doc · whatsapp", "opens it"),
        ("press word · excel · powerpoint · outlook · notepad", "opens the app"),
        ("open bbc dot co dot uk", "opens any website"),
        ("press settings  ·  press help", "VoiceType settings / this list"),
        ("add that to my dictionary", "saves the word you've selected, so it's spelled your way from now on"),
        ("add McAllister to my dictionary  ·  open dictionary", "adds a word / shows your dictionary"),
        ("pause listening", "pauses; press Resume or the shortcut to carry on where you left off"),
        ("stop listening", "turns dictation off"),
    ]),
]
