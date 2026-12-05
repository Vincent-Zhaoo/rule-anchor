"""
Shared helpers for RuleAnchor: user paths, config, rule parsing, snapshots.

The user owns exactly three things under the RuleAnchor home directory:

- rules.txt      the single source of truth for the rule text
- config.json    on/off switch, injection limits, language of the wrapper text
- history/       full snapshots of rules.txt, written before every change

Nothing in this module writes outside that home directory.
"""

import hashlib
import json
import math
import os
import re
import time
import tempfile
from contextlib import contextmanager
from pathlib import Path

HOME_ENV = "RULE_ANCHOR_HOME"
CLIENT_ENV = "RULE_ANCHOR_CLIENT"

# Claude Code passes an additionalContext of this many characters or fewer
# straight to the model. A longer one is written to the session file and only a
# preview reaches the model in that turn. max_chars is the user's setting and is
# not clamped, because the file is theirs; status warns above this value.
CLAUDE_DIRECT_CONTEXT_CHARS = 10000

DEFAULT_CONFIG = {
    "enabled": True,
    "lang": "en",
    "max_tokens": 2500,
    "max_chars": CLAUDE_DIRECT_CONTEXT_CHARS,
    "history_limit": 50,
    "next_id": 1,
    "model": "",
    "input_price": None,
    "cached_input_price": None,
}

# [R001] text  -> a rule that already carries a stable id
RULE_ID_RE = re.compile(r"^\[([Rr]\d{3,})\]\s*(.*)$")
HEADING_RE = re.compile(r"^#{1,6}\s+\S")
COMMENT_PREFIX = ";"

MAX_HISTORY_HARD_CAP = 200


def home():
    """Return the RuleAnchor home directory (never creates it)."""
    override = os.environ.get(HOME_ENV)
    if override:
        return Path(override).expanduser()
    client = os.environ.get(CLIENT_ENV) or "claude"
    if client not in ("claude", "codex"):
        raise ValueError("RULE_ANCHOR_CLIENT must be claude or codex")
    directory = ".codex" if client == "codex" else ".claude"
    return Path.home() / directory / "rule-anchor"


def rules_path():
    return home() / "rules.txt"


def config_path():
    return home() / "config.json"


def history_dir():
    return home() / "history"


def proposals_dir():
    """Scratch directory for prepared proposals; writes may delete files here.

    Everything outside this directory is read-only input, so a mistyped --file
    can never remove a file the user did not hand over for this purpose.
    """
    return home() / "proposals"


def rules_revision():
    """
    Return a short hash of the current rules.txt, or "" when it is missing.

    A proposal records this value when it is prepared. The write refuses when
    the file changed in the meantime, so a confirmation cannot be applied to a
    rule set the user never saw.
    """
    path = rules_path()
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        data = b""
    return hashlib.sha256(data).hexdigest()[:16]


def state_path():
    """Last injection result, rewritten on every prompt (never appended)."""
    return home() / "last_inject.json"


# --------------------------------------------------------------------------- #
# config
# --------------------------------------------------------------------------- #

def load_config():
    """
    Read config.json.

    :return: (config, problems) where problems is a list of human readable
        strings. A missing file is not a problem: the defaults apply.
        A corrupt file is a problem and the defaults apply as well.
    """
    problems = []
    config = dict(DEFAULT_CONFIG)
    path = config_path()
    if not path.exists():
        return config, problems

    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        problems.append("config.json cannot be read: %s" % exc)
        return config, problems

    try:
        loaded = json.loads(raw)
    except ValueError as exc:
        problems.append("config.json is not valid JSON: %s" % exc)
        return config, problems

    if not isinstance(loaded, dict):
        problems.append("config.json must contain a JSON object, got %s" % type(loaded).__name__)
        return config, problems

    if "enabled" in loaded:
        if isinstance(loaded["enabled"], bool):
            config["enabled"] = loaded["enabled"]
        else:
            problems.append("config.enabled must be true or false, using default")
    if "lang" in loaded:
        if isinstance(loaded["lang"], str) and loaded["lang"] in ("en", "zh"):
            config["lang"] = loaded["lang"]
        else:
            problems.append("config.lang must be \"en\" or \"zh\", using default")
    if "max_tokens" in loaded:
        value = loaded["max_tokens"]
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            config["max_tokens"] = value
        else:
            problems.append("config.max_tokens must be a positive integer, using default")
    if "max_chars" in loaded:
        value = loaded["max_chars"]
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            config["max_chars"] = value
        else:
            problems.append("config.max_chars must be a positive integer, using default")
    if "next_id" in loaded:
        value = loaded["next_id"]
        if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
            config["next_id"] = value
        else:
            problems.append("config.next_id must be a positive integer, using default")
    if "model" in loaded:
        if isinstance(loaded["model"], str):
            config["model"] = loaded["model"]
        else:
            problems.append("config.model must be a string, using default")
    for key in ("input_price", "cached_input_price"):
        if key in loaded:
            value = loaded[key]
            if value is None:
                config[key] = None
            elif isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                config[key] = float(value)
            else:
                problems.append("config.%s must be a number or null, using default" % key)
    if "history_limit" in loaded:
        value = loaded["history_limit"]
        if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MAX_HISTORY_HARD_CAP:
            config["history_limit"] = value
        else:
            problems.append(
                "config.history_limit must be an integer between 1 and %d, using default"
                % MAX_HISTORY_HARD_CAP
            )
    return config, problems


def save_config(config):
    """Write config.json atomically, creating the home directory if needed."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, json.dumps(config, indent=2, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# rules text
# --------------------------------------------------------------------------- #

class Entry(object):
    """One physical line of rules.txt, classified."""

    __slots__ = ("kind", "rule_id", "text", "line_no", "raw")

    def __init__(self, kind, text="", rule_id=None, line_no=0, raw=""):
        self.kind = kind          # "rule" | "heading" | "comment" | "blank"
        self.text = text
        self.rule_id = rule_id
        self.line_no = line_no
        self.raw = raw

    def render(self):
        if self.kind == "rule":
            if self.rule_id:
                return "[%s] %s" % (self.rule_id, self.text)
            return self.text
        return self.raw

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Entry(%s, %r, id=%r)" % (self.kind, self.text, self.rule_id)


def parse_rules(text):
    """
    Split rules.txt into entries.

    Line grammar, kept deliberately simple so the file can be edited by hand:

    - ``[R001] some text``  a rule with a stable id
    - ``plain text``        a rule without an id (legacy or hand typed)
    - ``## Section``        a heading, rendered as-is
    - ``; note``            a comment, never injected
    - empty line            a paragraph break, rendered as-is
    """
    entries = []
    for index, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            entries.append(Entry("blank", line_no=index, raw=""))
            continue
        if stripped.startswith(COMMENT_PREFIX):
            entries.append(Entry("comment", line_no=index, raw=raw))
            continue
        match = RULE_ID_RE.match(stripped)
        if match:
            entries.append(
                Entry("rule", text=match.group(2).strip(), rule_id=match.group(1).upper(),
                      line_no=index, raw=raw)
            )
            continue
        if HEADING_RE.match(stripped):
            entries.append(Entry("heading", text=stripped, line_no=index, raw=raw))
            continue
        entries.append(Entry("rule", text=stripped, line_no=index, raw=raw))
    return entries


def render_entries(entries):
    """Turn entries back into rules.txt text (always ends with one newline)."""
    lines = [entry.render() for entry in entries]
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines) + "\n" if lines else ""


def rule_entries(entries):
    return [entry for entry in entries if entry.kind == "rule" and entry.text]


def next_rule_id(entries, floor=0):
    """
    Return the next free R### id, at least R001.

    :param floor: lowest id that may be handed out. The management script
        passes the stored next_id, so an id deleted earlier is not reused
        while a proposal shown before the deletion may still point at it.
    """
    highest = max(0, floor - 1)
    for entry in entries:
        if entry.rule_id:
            highest = max(highest, int(entry.rule_id[1:]))
    return "R%03d" % (highest + 1)


def duplicate_rule_ids(entries):
    """
    Return [(rule_id, [line numbers])] for ids that appear more than once.

    A duplicate id makes edit and remove ambiguous, so every write is refused
    until the user fixes the file. The line numbers come from parse_rules,
    which counts from 1.
    """
    seen = {}
    for entry in entries:
        if entry.kind == "rule" and entry.rule_id:
            seen.setdefault(entry.rule_id, []).append(entry.line_no)
    duplicates = []
    for rule_id in sorted(seen):
        lines = seen[rule_id]
        if len(lines) > 1:
            duplicates.append((rule_id, lines))
    return duplicates


def normalize_text(text, floor=0):
    """
    Give every id-less rule a stable id, keep headings and comments untouched.

    :param floor: lowest id that may be handed out, so ids deleted earlier are
        not reused.
    :return: (new_text, changed) -- changed is False when the text is unchanged.
    """
    entries = parse_rules(text)
    highest = max(0, floor - 1)
    for entry in entries:
        if entry.rule_id:
            highest = max(highest, int(entry.rule_id[1:]))
    changed = False
    for entry in entries:
        if entry.kind == "rule" and entry.text and not entry.rule_id:
            highest += 1
            entry.rule_id = "R%03d" % highest
            changed = True
    if not changed:
        return text, False
    return render_entries(entries), True


def read_rules_text():
    """
    Read rules.txt.

    :return: (text, error) -- error is a string when the file exists but cannot
        be read. A missing file returns ("", None).
    """
    path = rules_path()
    if not path.exists():
        return "", None
    try:
        # utf-8-sig strips a BOM left by Windows editors, so the first rule keeps
        # its id instead of being read as "[R001] ..." text under an unnamed rule.
        return path.read_text(encoding="utf-8-sig"), None
    except OSError as exc:
        return "", "rules.txt cannot be read: %s" % exc
    except UnicodeDecodeError as exc:
        return "", "rules.txt is not valid UTF-8: %s" % exc


def write_text_atomic(path, text):
    """Write UTF-8 text through a temporary file so a crash cannot truncate it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix="." + path.name + "-", suffix=".tmp",
                                        dir=str(path.parent))
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            if path.exists():
                os.chmod(str(temporary), path.stat().st_mode & 0o777)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temporary), str(path))
    finally:
        if temporary.exists():
            temporary.unlink()


@contextmanager
def write_lock(timeout=10):
    """Serialize management read/plan/snapshot/write; released by the OS on exit.

    Manual editors do not take this advisory lock. Never unlink the lock file:
    doing so would let a new process lock a different inode.
    """
    directory = home()
    directory.mkdir(parents=True, exist_ok=True)
    with open(str(directory / ".write.lock"), "a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
        else:
            import fcntl
        deadline = time.monotonic() + timeout
        while True:
            try:
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (BlockingIOError, OSError):
                if time.monotonic() >= deadline:
                    raise OSError("another RuleAnchor writer holds the lock; retry later")
                time.sleep(0.05)
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)



# --------------------------------------------------------------------------- #
# size and cost
# --------------------------------------------------------------------------- #

# Ranges that count as Chinese for the estimate: CJK symbols and punctuation,
# extension A, unified ideographs, compatibility ideographs, fullwidth forms.
CJK_RANGES = (
    (0x3000, 0x303F),
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xF900, 0xFAFF),
    (0xFF00, 0xFFEF),
)

# Calibrated on the 43-rule set used by the author: 2,924 characters estimate
# to 1,556 tokens, against 1,534 tokens measured with a real tokenizer.
CJK_TOKEN_WEIGHT = 0.6
OTHER_TOKEN_WEIGHT = 0.25

_TIKTOKEN_ENCODER = None
_TIKTOKEN_LOADED = False


def _tiktoken_encoder():
    """
    Return a tiktoken encoder when the package is installed, else None.

    tiktoken applies the selected OpenAI BPE table. It is a proxy count, not
    an exact Anthropic/DeepSeek count or a complete request token count. The method is recorded with each measurement,
    so the output can say which counter produced the number.
    """
    global _TIKTOKEN_ENCODER, _TIKTOKEN_LOADED
    if _TIKTOKEN_LOADED:
        return _TIKTOKEN_ENCODER
    _TIKTOKEN_LOADED = True
    try:
        import tiktoken
    except ImportError:
        return None
    # get_encoding can download missing vocabularies. Only use an existing cache;
    # otherwise stay fully offline. No dependency or vocabulary is auto-installed.
    cache_dir = os.environ.get("TIKTOKEN_CACHE_DIR", os.environ.get(
        "DATA_GYM_CACHE_DIR", str(Path(tempfile.gettempdir()) / "data-gym-cache")))
    for name in ("o200k_base", "cl100k_base"):
        url = "https://openaipublic.blob.core.windows.net/encodings/%s.tiktoken" % name
        cache_file = Path(cache_dir) / hashlib.sha1(url.encode()).hexdigest()
        if not cache_file.is_file():
            continue
        try:
            # Verify the cached vocabulary before letting tiktoken use it. A bad
            # cache would otherwise make tiktoken silently re-download the file.
            from tiktoken_ext import openai_public
            import inspect
            source = inspect.getsource(getattr(openai_public, name))
            expected = re.search(r'expected_hash="([a-f0-9]{64})"', source)
            if not expected or hashlib.sha256(cache_file.read_bytes()).hexdigest() != expected.group(1):
                continue
            _TIKTOKEN_ENCODER = tiktoken.get_encoding(name)
            return _TIKTOKEN_ENCODER
        except Exception:  # noqa: BLE001 - use the offline heuristic
            continue
    return None


def estimate_tokens(text):
    """
    Estimate a token count without a tokenizer.

    :param text: the text that will be injected.
    :return: estimated tokens, rounded up.
    """
    cjk = 0
    for character in text:
        code = ord(character)
        for low, high in CJK_RANGES:
            if low <= code <= high:
                cjk += 1
                break
    other = len(text) - cjk
    return int(math.ceil(cjk * CJK_TOKEN_WEIGHT + other * OTHER_TOKEN_WEIGHT))


def measure_tokens(text):
    """
    Count the tokens in a piece of text.

    :return: (proxy token count, method). "tiktoken:<encoding>" identifies
        the selected BPE table; "estimate" is the offline heuristic.
    """
    encoder = _tiktoken_encoder()
    if encoder is not None:
        try:
            return len(encoder.encode(text)), "tiktoken:%s" % encoder.name
        except Exception:  # noqa: BLE001 - fall back rather than break the hook
            pass
    return estimate_tokens(text), "estimate"


def measure(text):
    """Return characters, tokens and the counting method for one piece of text."""
    tokens, method = measure_tokens(text)
    return {"chars": len(text), "tokens": tokens, "token_method": method}


def over_budget(measurement, config):
    """
    Return which limits a measurement breaks.

    :return: dict with two booleans, "tokens" and "chars".
    """
    return {
        "tokens": measurement["tokens"] > config["max_tokens"],
        "chars": measurement["chars"] > config["max_chars"],
    }


def within_budget(measurement, config):
    """True when the text fits both the token and the character limit."""
    exceeded = over_budget(measurement, config)
    return not exceeded["tokens"] and not exceeded["chars"]


# Legacy unverified input prices per million tokens, inherited from the original
# pre-release README. Do not present this table as current vendor pricing.
# Patterns are matched as substrings, most specific first: "gemini 3.5 flash"
# also matches "gemini 3.5 flash-lite", so the longer pattern comes first.
# Prices go stale, so config.input_price and config.cached_input_price override
# this table, and an unknown model shows no amount at all.
MODEL_PRICES = (
    (("fable 5.1", "fable-5-1"), 10.0, 0.25, "$"),
    (("opus 5.5", "opus-5-5"), 4.0, 0.20, "$"),
    (("sonnet 5.5", "sonnet-5-5"), 2.0, 0.20, "$"),
    (("haiku 5.5", "haiku-5-5"), 0.10, 0.01, "$"),
    (("gpt-6 astra", "gpt-6-astra"), 10.0, 1.0, "$"),
    (("gpt-6.1 sol", "gpt-6.1-sol", "gpt-6-1-sol"), 2.0, 0.10, "$"),
    (("gpt-6.1 terra", "gpt-6.1-terra", "gpt-6-1-terra"), 1.0, 0.05, "$"),
    (("gpt-6 luna", "gpt-6-luna"), 0.10, 0.01, "$"),
    (("deepseek flash", "deepseek-flash", "v4.1-flash", "v4-1-flash"), 0.30, 0.006, "$"),
    (("deepseek pro", "deepseek-pro", "v4-pro"), 1.32, 0.044, "$"),
    (("glm-5.3", "glm-5-3"), 8.0, 2.0, "¥"),
    (("kimi k3.1", "kimi-k3.1", "k3.1-pro"), 2.0, 0.20, "$"),
    (("kimi k3", "kimi-k3"), 3.0, 0.30, "$"),
    (("kimi k2.6", "kimi-k2.6"), 0.95, 0.16, "$"),
    (("kimi k2.7", "kimi-k2.7"), 0.95, 0.19, "$"),
    (("gemini 4 argon", "gemini-4-argon"), 2.0, 0.10, "$"),
    (("gemini 3.8 flash", "gemini-3.8-flash", "gemini-3-8-flash"), 0.75, 0.075, "$"),
    (("gemini 3.5 flash-lite", "gemini-3.5-flash-lite", "gemini-3-5-flash-lite"), 0.30, 0.03, "$"),
    (("gemini 3.5 flash", "gemini-3.5-flash", "gemini-3-5-flash"), 1.50, 0.15, "$"),
    (("gemini 3.1 pro", "gemini-3.1-pro", "gemini-3-1-pro"), 2.0, 0.20, "$"),
    (("gemini 2.5 pro", "gemini-2.5-pro", "gemini-2-5-pro"), 1.25, 0.125, "$"),
    (("gemini 2.5 flash", "gemini-2.5-flash", "gemini-2-5-flash"), 0.30, 0.03, "$"),
)


def current_model(config):
    """
    Return the model name to price, or "" when it is unknown.

    config.model wins. Otherwise ANTHROPIC_MODEL is read, which Claude Code
    exposes for the running model. A hook cannot see the model of the current
    request, so this is the closest source available.
    """
    if config.get("model"):
        return config["model"]
    return os.environ.get("ANTHROPIC_MODEL", "")


def price_for(config):
    """
    Return (model, miss price, hit price, currency, source) or None.

    Prices are per million input tokens. source is "config" or "table", which
    tells the caller how much to trust the number.
    """
    model = current_model(config)
    if config.get("input_price") is not None:
        return (model or "configured", config["input_price"],
                config.get("cached_input_price"), "$", "config")
    lowered = model.lower()
    for patterns, miss, hit, currency in MODEL_PRICES:
        if any(pattern in lowered for pattern in patterns):
            return (model, miss, hit, currency, "table")
    return None


# --------------------------------------------------------------------------- #
# history
# --------------------------------------------------------------------------- #

def snapshot(reason):
    """
    Copy the current rules.txt into history/.

    :param reason: short tag such as "add", "remove", "rollback"
    :return: Path of the snapshot, or None when there was nothing to copy.
    """
    path = rules_path()
    if not path.exists():
        return None
    directory = history_dir()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = directory / ("%s_%s.txt" % (stamp, _safe_tag(reason)))
    counter = 1
    while target.exists():
        counter += 1
        # An underscore keeps the counter after the base name in a text sort.
        # With "-2" the colliding snapshot sorted before the original when the
        # filesystem reported the same modification time for both.
        target = directory / ("%s_%s_%03d.txt" % (stamp, _safe_tag(reason), counter))
    write_text_atomic(target, path.read_text(encoding="utf-8-sig"))
    return target


def list_snapshots():
    """
    Return snapshots newest first.

    Snapshot names share a second-resolution timestamp, and a same-second
    collision appends "-2", which sorts before ".txt" when compared as text.
    Sorting by modification time avoids restoring an older snapshot.
    """
    directory = history_dir()
    if not directory.exists():
        return []
    return sorted(
        directory.glob("*.txt"),
        key=lambda item: (item.stat().st_mtime_ns, item.name),
        reverse=True,
    )


def prune_history(limit):
    for stale in list_snapshots()[limit:]:
        try:
            stale.unlink()
        except OSError:
            pass


def _safe_tag(reason):
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", reason or "change").strip("-")
    return cleaned or "change"


# --------------------------------------------------------------------------- #
# last injection state
# --------------------------------------------------------------------------- #

def read_state(session=None):
    path = session_state_path(session) if session else state_path()
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def session_state_path(session):
    key = hashlib.sha256(session.encode("utf-8")).hexdigest()[:24]
    return home() / "sessions" / (key + ".json")


def write_state(state):
    try:
        text = json.dumps(state, ensure_ascii=False) + "\n"
        if state.get("session_id"):
            write_text_atomic(session_state_path(state["session_id"]), text)
        write_text_atomic(state_path(), text)
        return None
    except OSError as exc:
        return "cannot record injection state: %s" % exc
