"""Config, runtime state, pushed data and the GIF library."""
import json
import logging
import os
import re
import threading
import time
from collections import OrderedDict, deque
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageSequence

from . import plugin, schedule, seasons
from .gfx import H, W
from .sketch import Sketch

log = logging.getLogger("pixelpane.state")
HOME = Path(os.environ.get("PIXELPANE_HOME", "/opt/pixelpane"))
VAR = Path(os.environ.get("PIXELPANE_STATE", "/var/lib/pixelpane"))
DEFAULTS = json.loads(Path(__file__).with_name("default_config.json").read_text())


def _atomic_write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    os.replace(tmp, path)


def _read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


# Settings that moved into plugin sections (2026-10-12); old saved configs are moved over.
MOVED = {"weather_fallback": ("weather", None), "birthday": ("seasonal", "birthday"),
         "holiday_share": ("seasonal", "holiday_share"), "generative": ("generative", "scenes"),
         "theme_gif_share": ("gifs", "theme_share"), "art_hosts": ("now_playing", "art_hosts")}


def migrate(saved):
    """Move pre-plugin keys into config["plugins"] and drop the removed api_token;
    returns (config, changed)."""
    changed = "api_token" in saved
    saved.pop("api_token", None)
    for old, (name, key) in MOVED.items():
        if old in saved:
            value = saved.pop(old)
            section = saved.setdefault("plugins", {}).setdefault(name, {})
            if key is None and isinstance(value, dict):
                section.update(value)
            else:
                section[key] = value
            changed = True
    return saved, changed


def merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


class State:
    """Everything the player, the web API and Home Assistant share."""

    def __init__(self):
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.config_path = VAR / "config.json"
        self.state_path = VAR / "state.json"
        self.data_path = VAR / "data.json"
        saved, moved = migrate(_read(self.config_path))
        if moved:
            _atomic_write(self.config_path, saved)
        self.config = merge(DEFAULTS, saved)
        seasons.configure(self.config.get("themes"))
        saved = _read(self.state_path)
        self.power = saved.get("power", True)
        self.brightness = saved.get("brightness", self.config["brightness"])
        self.pinned = saved.get("pinned")
        # Pushed data survives restarts; a deploy must not blank the widgets.
        self.data = {k: tuple(v) for k, v in _read(self.data_path).items()}
        self.notifications = deque(maxlen=20)
        self.play_next = None
        self.skip = False
        self.label = "starting"
        self.now = {"source": "starting"}  # what the player is on and why (see Player.mark)
        self.last_frame = Image.new("RGB", (W, H))
        self.started = time.time()
        self.override_until = 0.0   # "turn on anyway" during scheduled off time, until then
        self.sketch = Sketch(VAR / "sketch.png")   # the Draw and Animate pages' drawing
        self._saved = {}   # plugin name -> its dict kept across restarts (see saved())

    # -- persistence --
    def save_state(self):
        with self.lock:
            _atomic_write(self.state_path, {"power": self.power, "brightness": self.brightness,
                                            "pinned": self.pinned})

    def saved(self, name):
        """A plugin's dict that survives restarts (VAR/saved/<name>.json). Change it, then save(name)."""
        with self.lock:
            if name not in self._saved:
                self._saved[name] = _read(self._saved_path(name))
            return self._saved[name]

    def save(self, name):
        with self.lock:
            _atomic_write(self._saved_path(name), self._saved.get(name, {}))

    @staticmethod
    def _saved_path(name):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(name)):
            raise ValueError(f"bad name for saved plugin state: {name!r}")
        return VAR / "saved" / f"{name}.json"

    def update_config(self, changes, replace=()):
        """Merge changes into the saved config; keys in `replace` are swapped whole instead."""
        with self.lock:
            saved = merge(_read(self.config_path), changes)
            for k in replace:
                saved[k] = changes[k]
            _atomic_write(self.config_path, saved)
            self.config = merge(DEFAULTS, saved)
            seasons.configure(self.config.get("themes"))

    # -- controls (each wakes the player) --
    def set(self, power=None, brightness=None):
        with self.lock:
            if power is not None:
                self.power = bool(power)
                sched = self.scheduled()
                # Turning on during quiet hours overrides them until they end.
                self.override_until = sched["until"].timestamp() if self.power and sched["off"] else 0.0
            if brightness is not None:
                self.brightness = max(1, min(100, int(brightness)))
        self.save_state()
        self.wake.set()

    def pin(self, scene, params=None, minutes=None):
        with self.lock:
            self.pinned = None if not scene else {
                "scene": scene, "params": params or {},
                "until": time.time() + minutes * 60 if minutes else None}
        self.save_state()
        self.wake.set()

    # -- schedule --
    def scheduled(self, at=None):
        """What config["schedule"] says for now (see pixelpane.schedule)."""
        return schedule.active(self.config.get("schedule") or [], at or now())

    def schedule_status(self):
        sched = self.scheduled()
        overridden = sched["off"] and now().timestamp() < self.override_until
        return {"off": sched["off"] and not overridden, "overridden": overridden,
                "until": sched["until"].isoformat(timespec="minutes") if sched["until"] else None,
                "brightness": sched["brightness"], "playlist": sched["rotation"] is not None,
                "rules": sched["rules"]}

    def effective_power(self):
        """On, unless switched off or in scheduled off time (not overridden)."""
        if not self.power:
            return False
        return not (self.scheduled()["off"] and now().timestamp() >= self.override_until)

    def effective_brightness(self):
        dim = self.scheduled()["brightness"]
        return self.brightness if dim is None else min(self.brightness, dim)

    def rotation(self):
        """The playlist for now: a scheduled one if a rule says so, else the config's."""
        return self.scheduled()["rotation"] or self.config["rotation"] or ["gif"]

    def notify(self, item):
        self.notifications.append(item)
        self.wake.set()

    def skip_scene(self):
        """End the current scene (not a notification) and move on."""
        self.skip = True
        self.wake.set()

    def request(self, scene, params=None):
        self.play_next = {"scene": scene, "params": params or {}}
        self.wake.set()

    def put_data(self, key, payload):
        with self.lock:
            self.data[key] = (time.time(), payload)
            _atomic_write(self.data_path, self.data)

    def data_pushed_at(self, key):
        """When key was last pushed (time.time()), or None if it never was."""
        with self.lock:
            item = self.data.get(key)
        return item[0] if item else None

    def get_data(self, key):
        with self.lock:
            item = self.data.get(key)
        if not item:
            return None
        ttl = plugin.data_ttl(self.config, key)
        if ttl is None:  # no enabled plugin takes this key
            return None
        return item[1] if time.time() - item[0] < ttl * 60 else None

    def active_pin(self):
        with self.lock:
            p = self.pinned
            if p and p.get("until") and time.time() > p["until"]:
                self.pinned = p = None
                self.save_state()
            return p

    def themes(self, today=None):
        b = plugin.settings(self.config, "seasonal").get("birthday") or {}
        birthday = (b["month"], b["day"]) if b.get("month") and b.get("day") else None
        return seasons.active_themes(today or date.today(), birthday)

    def close_holidays(self, today=None):
        """Today's holidays whose big day is within the seasonal plugin's countdown_days
        (0 = off), so they can take over in the run-up."""
        today = today or date.today()
        days = plugin.settings(self.config, "seasonal").get("countdown_days") or 0
        out = []
        for t in self.themes(today):
            left = seasons.days_until(t, today)
            if left is not None and 0 <= left <= days:
                out.append(t)
        return out


class GifLibrary:
    """Repo GIFs (gifs/, gifs/themes/<t>/) plus web uploads (uploads/all|<t>/)."""

    # drafts (generated, not yet saved) can be played by id but are never in the library
    ROOTS = {"repo": HOME / "gifs", "upload": VAR / "uploads", "draft": VAR / "generated"}
    # a seasonal GIF plays at most this many times as often as an all-year one, so a
    # theme folder of six GIFs doesn't take a third of the slots and repeat all day
    THEME_BOOST = 5

    def __init__(self, state, rng):
        self.state, self.rng = state, rng
        self.bags = {}
        self.cache = OrderedDict()
        self.plays_path = VAR / "plays.json"
        self.plays = _read(self.plays_path) if self.plays_path.exists() else {}
        self.plays_saved = time.monotonic()

    def played(self, path):
        """Count a play (for the library's most and least played sorts). Saved at most once
        a minute, so a GIF every few seconds doesn't wear out the SD card."""
        gid = self.gif_id(path)
        if gid.startswith("draft/"):
            return
        p = self.plays.setdefault(gid, {"n": 0, "last": 0})
        p["n"] += 1
        p["last"] = int(time.time())
        if time.monotonic() - self.plays_saved > 60:
            self.save_plays()

    def save_plays(self):
        self.plays_saved = time.monotonic()
        try:
            _atomic_write(self.plays_path, self.plays)
        except OSError:
            log.warning("can't save play counts to %s", self.plays_path, exc_info=True)

    def _files(self, root, sub):
        d = root / sub if sub else root
        if not d.is_dir():
            return []
        return sorted(p for p in d.iterdir() if p.suffix.lower() == ".gif" and p.is_file())

    def gif_id(self, path):
        for name, root in self.ROOTS.items():
            try:
                return f"{name}/{path.relative_to(root)}"
            except ValueError:
                continue
        return str(path)

    def resolve(self, gif_id):
        name, _, rel = str(gif_id).partition("/")
        root = self.ROOTS.get(name)
        if not root or not rel:
            return None
        # resolve() and compare: an absolute rel ("upload//etc/passwd") or a symlink
        # must never reach a file outside the library folder
        p = root / rel
        try:
            inside = p.resolve().is_relative_to(root.resolve())
        except (OSError, ValueError):
            return None
        return p if inside and p.is_file() and p.suffix.lower() == ".gif" else None

    def everything(self):
        """(path, folder theme or "all") for every GIF, wherever it lives."""
        out = []
        for theme in ["all"] + list(seasons.THEMES):
            for p in (self._files(self.ROOTS["repo"], f"themes/{theme}" if theme != "all" else None)
                      + self._files(self.ROOTS["upload"], theme)):
                out.append((p, theme))
        return out

    def meta(self, path):
        return (self.state.config.get("gif_meta") or {}).get(self.gif_id(path)) or {}

    def theme(self, path, folder_theme):
        """The theme a GIF plays under: its folder's, unless it was moved in the page or API."""
        return self.meta(path).get("theme") or folder_theme

    def pool(self, theme=None):
        want = theme or "all"
        hidden = set(self.state.config.get("hidden_gifs", []))
        return [p for p, t in self.everything()
                if self.theme(p, t) == want and self.gif_id(p) not in hidden]

    def listing(self):
        out = []
        hidden = set(self.state.config.get("hidden_gifs", []))
        for p, folder in self.everything():
            gid = self.gif_id(p)
            out.append({"id": gid, "name": p.name, "theme": self.theme(p, folder),
                        "category": self.category(p), "default_theme": folder,
                        "default_category": self.file_category(p), "moved": bool(self.meta(p)),
                        "upload": gid.startswith("upload/"), "hidden": gid in hidden,
                        "added": int(p.stat().st_mtime), "plays": self.plays.get(gid, {}).get("n", 0),
                        "last_played": self.plays.get(gid, {}).get("last", 0)})
        return out

    def classify(self, ids, category=None, theme=None, reset=False):
        """Move GIFs to another category and/or theme ("all" = every day). Returns how many.
        Overrides live in config["gif_meta"], so they survive deploys that rewrite gifs/."""
        homes = {self.gif_id(p): (p, t) for p, t in self.everything()}
        meta = {k: dict(v) for k, v in (self.state.config.get("gif_meta") or {}).items() if k in homes}
        n = 0
        for gid in ids:
            if gid not in homes:
                continue
            p, folder = homes[gid]
            m = {} if reset else meta.get(gid, {})
            if category is not None:
                m["category"] = category
            if theme is not None:
                m["theme"] = theme
            # an override that matches where the file already is, is no override
            if m.get("category") == self.file_category(p):
                m.pop("category")
            if m.get("theme") == folder:
                m.pop("theme")
            if m:
                meta[gid] = m
            else:
                meta.pop(gid, None)
            n += 1
        self.state.update_config({"gif_meta": meta}, replace=("gif_meta",))
        self.bags.clear()
        return n

    def rename_category(self, old, new):
        ids = [self.gif_id(p) for p, _ in self.everything() if self.category(p) == old]
        return self.classify(ids, category=new) if ids else 0

    def _draw(self, key, files):
        bag = self.bags.get(key)
        if not bag:
            bag = list(files)
            self.rng.shuffle(bag)
            self.bags[key] = bag
        while bag:
            p = bag.pop()
            if p in files:
                return p
        return None

    @staticmethod
    def file_category(path):
        """GIFs are named <category>-<what-it-shows>.gif."""
        return path.stem.split("-", 1)[0].lower() if "-" in path.stem else "other"

    def category(self, path):
        return self.meta(path).get("category") or self.file_category(path)

    def categories(self):
        return sorted({self.category(p) for p in self.pool()})

    def next(self, category=None):
        if category:
            files = [p for p in self.pool() if self.category(p) == category]
            return self._draw(f"cat:{category}", files) if files else None
        themed = [(t, self.pool(t)) for t in self.state.themes()]
        themed = [(t, f) for t, f in themed if f]
        close = [(t, f) for t, f in themed if t in self.state.close_holidays()]
        themed = close or themed   # in a holiday's last days, its GIFs get the themed share to themselves
        files = self.pool()
        if themed and self.rng.random() < self.theme_share(sum(len(f) for _, f in themed), len(files)):
            # weighted by folder size, so each themed GIF is as likely as any other
            t, picks = self.rng.choices(themed, weights=[len(f) for _, f in themed])[0]
            return self._draw(t, picks)
        return self._draw("all", files) if files else None

    def theme_share(self, n_themed, n_all):
        """The setting's share, capped so a seasonal GIF plays at most THEME_BOOST times as
        often as an all-year one."""
        boosted = self.THEME_BOOST * n_themed
        cap = boosted / (boosted + n_all) if n_all else 1.0
        return min(plugin.settings(self.state.config, "gifs")["theme_share"], cap)

    def gif_size(self):
        """GIFs play at full resolution on a bigger square panel (64x64); otherwise 32x32."""
        p = self.state.config.get("panel") or {}
        cols, rows = int(p.get("cols", 32)), int(p.get("rows", 32))
        return (cols, rows) if cols == rows and cols > W else (W, H)

    def frames(self, path):
        size = self.gif_size()
        key = f"{path}@{size[0]}"
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        try:
            frames = decode_gif(path, size=size)
        except (OSError, ValueError):
            frames = []
        self.cache[key] = frames
        if len(self.cache) > 16:
            self.cache.popitem(last=False)
        return frames


def fit(img, smooth=False, size=(W, H)):
    """Fit one frame to `size` (the 32x32 canvas by default).

    Pixel art (the default) is fitted whole: whole-number scaling when it is
    smaller than the panel so it stays crisp, a box filter when it is bigger, and
    black around it, never cropped. Photos (smooth=True) fill the panel instead.
    """
    w, h = img.size
    tw, th = size
    if (w, h) == (tw, th):
        return img
    if smooth:  # photos and smooth art: fill and center-crop
        s = min(w, h)
        img = img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
        return img.resize((tw, th), Image.LANCZOS)
    scale = min(tw / w, th / h)
    if scale >= 1:
        k = int(scale)
        img = img.resize((w * k, h * k), Image.NEAREST)
    else:
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.BOX)
    canvas = Image.new("RGB", (tw, th))
    canvas.paste(img, ((tw - img.width) // 2, (th - img.height) // 2))
    return canvas


def content_box(frames, threshold=16):
    """The smallest box holding everything not black, across all frames."""
    box = None
    for f in frames:
        b = f.convert("L").point(lambda v: 255 if v > threshold else 0).getbbox()
        if b:
            box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    return box


UPLOAD_FORMATS = ["GIF", "PNG", "JPEG", "WEBP", "BMP"]   # nothing else is opened (EPS would run Ghostscript)


def decode_gif(path, smooth=False, limit=400, size=(W, H)):
    raw = []
    with Image.open(path, formats=UPLOAD_FORMATS) as im:
        for i, frame in enumerate(ImageSequence.Iterator(im)):
            if i >= limit:
                break
            rgba = frame.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
            raw.append((Image.alpha_composite(bg, rgba).convert("RGB"), max(20, frame.info.get("duration") or 100) / 1000))
    if not raw:
        return []
    imgs = [f for f, _ in raw]
    if not smooth and imgs[0].size != tuple(size):
        # Sprites often sit in a big empty cell: trim to the art (same box for every
        # frame, so the animation doesn't jitter) before fitting it.
        box = content_box(imgs)
        w, h = imgs[0].size
        if box and (box[2] - box[0]) * (box[3] - box[1]) < 0.9 * w * h:
            imgs = [f.crop(box) for f in imgs]
    return [(fit(f, smooth, size), hold) for f, (_, hold) in zip(imgs, raw)]


def convert_upload(src, dest, smooth=False):
    """Save any image or animation as a 32x32 looping GIF."""
    frames = decode_gif(src, smooth)
    if not frames:
        raise ValueError("no frames")
    dest.parent.mkdir(parents=True, exist_ok=True)
    imgs = [f for f, _ in frames]
    imgs[0].save(dest, save_all=True, append_images=imgs[1:], loop=0,
                 duration=[int(d * 1000) for _, d in frames], disposal=1)
    return len(imgs)


def now():
    return datetime.now()
