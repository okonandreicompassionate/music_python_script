import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import requests
import threading
import subprocess
import re
import sys
import webbrowser
import shutil
import importlib.util
import csv
import json
import math
import queue
import random
import time
import unicodedata
import difflib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

APP_DIR = Path(__file__).resolve().parent
FFMPEG = APP_DIR / "ffmpeg.exe"

# Hide the console window that pops up on Windows when running subprocesses
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

GENRES = [
    "Afrobeats", "Amapiano", "Nigerian Street Pop",
    "Hip-Hop", "R&B", "Dancehall", "EDM",
    "House", "Reggaeton", "Gospel"
]

EXCLUDE = [
    "dj mix", "dj set", "mega mix", "megamix",
    "playlist", "compilation", "continuous mix",
    "nonstop mix", "non-stop mix", "full album",
    "album mix", "live set", "concert", "reaction",
    "karaoke", "instrumental mix"
]

OFFICIAL_TERMS = [
    "official audio",
    "official music video",
    "official video",
    "official lyric video"
]


def duration_seconds(value):
    match = re.fullmatch(
        r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value
    )
    if not match:
        return 0

    hours, minutes, seconds = match.groups()
    return (
        int(hours or 0) * 3600
        + int(minutes or 0) * 60
        + int(seconds or 0)
    )


def format_duration(seconds):
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)

    if hours:
        return f"{hours}:{minutes:02}:{seconds:02}"

    return f"{minutes}:{seconds:02}"


class PartyCollector:
    def __init__(self, root):
        self.root = root
        self.root.title("Party Music Collector")
        self.root.geometry("1150x760")
        self.root.minsize(900, 600)

        self.results = []
        self.api_key = tk.StringVar()
        self.genre = tk.StringVar(value="Afrobeats")
        self.amount = tk.StringVar(value="50")
        self.output = tk.StringVar(
            value=str(Path.home() / "Music" / "Party Music")
        )
        self.status = tk.StringVar(value="Ready")
        self.detail = tk.StringVar(value="")
        self.exclude_var = tk.BooleanVar(value=True)
        self.official_var = tk.BooleanVar(value=True)

        self.bulk_win = None
        self.organise_win = None
        self.build_ui()

    def build_ui(self):
        main = ttk.Frame(self.root, padding=15)
        main.pack(fill="both", expand=True)

        ttk.Label(
            main,
            text="PARTY MUSIC COLLECTOR",
            font=("Segoe UI", 21, "bold")
        ).pack(anchor="w")

        ttk.Label(
            main,
            text="Discover individual tracks and organise your music.",
            font=("Segoe UI", 10)
        ).pack(anchor="w", pady=(0, 15))

        settings = ttk.LabelFrame(
            main, text="Search settings", padding=12
        )
        settings.pack(fill="x")

        ttk.Label(settings, text="YouTube API key").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Entry(
            settings, textvariable=self.api_key,
            show="*", width=65
        ).grid(row=0, column=1, padx=10, sticky="ew")

        ttk.Label(settings, text="Genre").grid(
            row=1, column=0, sticky="w", pady=10
        )
        ttk.Combobox(
            settings,
            textvariable=self.genre,
            values=GENRES,
            state="readonly",
            width=30
        ).grid(row=1, column=1, sticky="w", padx=10)

        ttk.Label(settings, text="Maximum results").grid(
            row=2, column=0, sticky="w"
        )
        ttk.Combobox(
            settings,
            textvariable=self.amount,
            values=["20", "30", "50"],
            state="readonly",
            width=10
        ).grid(row=2, column=1, sticky="w", padx=10)

        settings.columnconfigure(1, weight=1)

        folder = ttk.LabelFrame(
            main, text="Music destination", padding=10
        )
        folder.pack(fill="x", pady=10)

        ttk.Entry(
            folder, textvariable=self.output
        ).pack(side="left", fill="x", expand=True)

        ttk.Button(
            folder, text="Browse",
            command=self.choose_folder
        ).pack(side="right", padx=(8, 0))

        filters = ttk.LabelFrame(
            main, text="Track filters", padding=10
        )
        filters.pack(fill="x")

        ttk.Checkbutton(
            filters,
            text="Exclude DJ mixes, playlists, compilations and live sets",
            variable=self.exclude_var
        ).pack(anchor="w")

        ttk.Checkbutton(
            filters,
            text="Prioritise Official Audio / Official Music Video / Official Video",
            variable=self.official_var
        ).pack(anchor="w", pady=(5, 0))

        actions = ttk.Frame(main)
        actions.pack(fill="x", pady=10)

        ttk.Button(
            actions, text="SEARCH TRACKS",
            command=self.start_search
        ).pack(side="left")

        ttk.Button(
            actions, text="SELECT ALL",
            command=self.select_all
        ).pack(side="left", padx=5)

        ttk.Button(
            actions, text="CLEAR",
            command=self.clear_selection
        ).pack(side="left")

        ttk.Button(
            actions, text="OPEN YOUTUBE LINK",
            command=self.open_selected
        ).pack(side="left", padx=5)

        # Right side: first packed = rightmost
        ttk.Button(
            actions, text="IMPORT & CONVERT AUDIO",
            command=self.import_audio
        ).pack(side="right")

        self.download_btn = ttk.Button(
            actions, text="DOWNLOAD SELECTED AS MP3",
            command=self.download_selected
        )
        self.download_btn.pack(side="right", padx=5)

        ttk.Button(
            actions, text="BULK LIST IMPORT",
            command=self.open_bulk
        ).pack(side="right")

        ttk.Button(
            actions, text="ORGANISE FOLDER",
            command=self.open_organise
        ).pack(side="right", padx=5)

        results_frame = ttk.LabelFrame(
            main, text="Search results", padding=8
        )
        results_frame.pack(fill="both", expand=True)

        columns = ("title", "channel", "duration", "type", "url")

        self.table = ttk.Treeview(
            results_frame,
            columns=columns,
            show="headings",
            selectmode="extended"
        )

        headings = {
            "title": "Track",
            "channel": "Artist / Channel",
            "duration": "Duration",
            "type": "Upload type",
            "url": "YouTube URL"
        }

        widths = {
            "title": 270,
            "channel": 180,
            "duration": 75,
            "type": 150,
            "url": 350
        }

        for column in columns:
            self.table.heading(column, text=headings[column])
            self.table.column(
                column, width=widths[column],
                anchor="w"
            )

        scrollbar = ttk.Scrollbar(
            results_frame,
            orient="vertical",
            command=self.table.yview
        )

        self.table.configure(
            yscrollcommand=scrollbar.set
        )

        self.table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        progress_box = ttk.LabelFrame(
            main, text="Progress", padding=10
        )
        progress_box.pack(fill="x", pady=(10, 0))

        ttk.Label(progress_box, text="Current track").pack(anchor="w")
        self.track_progress = ttk.Progressbar(
            progress_box, mode="determinate", maximum=100
        )
        self.track_progress.pack(fill="x", pady=(2, 8))

        ttk.Label(progress_box, text="Overall").pack(anchor="w")
        self.progress = ttk.Progressbar(
            progress_box, mode="determinate"
        )
        self.progress.pack(fill="x", pady=(2, 8))

        ttk.Label(
            progress_box, textvariable=self.status,
            font=("Segoe UI", 10, "bold")
        ).pack(anchor="w")
        ttk.Label(
            progress_box, textvariable=self.detail
        ).pack(anchor="w")

    def open_bulk(self):
        if self.bulk_win is not None:
            self.bulk_win.lift()
            return

        if importlib.util.find_spec("yt_dlp") is None:
            messagebox.showerror(
                "yt-dlp missing",
                "Install it first:\n\npip install yt-dlp"
            )
            return

        if not FFMPEG.exists() and shutil.which("ffmpeg") is None:
            messagebox.showerror(
                "FFmpeg missing",
                "Put ffmpeg.exe beside party_collector.py."
            )
            return

        self.bulk_win = BulkImporter(self.root, self)

    def open_organise(self):
        if self.organise_win is not None:
            self.organise_win.lift()
            return
        self.organise_win = OrganiseWindow(self.root, self)

    def choose_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.output.set(folder)

    def set_status(self, message):
        self.root.after(
            0, lambda: self.status.set(message)
        )

    def is_excluded(self, title):
        title = title.lower()
        return any(word in title for word in EXCLUDE)

    def official_score(self, title, channel):
        title = title.lower()
        channel = channel.lower()

        score = 0

        for term in OFFICIAL_TERMS:
            if term in title:
                score += 10
                break

        if "topic" in channel:
            score += 5

        if "vevo" in channel:
            score += 5

        return score

    def start_search(self):
        if not self.api_key.get().strip():
            messagebox.showerror(
                "Missing API key",
                "Enter your YouTube API key."
            )
            return

        threading.Thread(
            target=self.search_youtube,
            daemon=True
        ).start()

    def search_youtube(self):
        self.set_status("Searching for individual tracks...")
        self.root.after(0, self.clear_results)

        key = self.api_key.get().strip()
        genre = self.genre.get()

        queries = [
            f"{genre} official audio",
            f"{genre} official music video"
        ]

        found = {}
        amount = int(self.amount.get())

        try:
            for query in queries:
                response = requests.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={
                        "part": "snippet",
                        "q": query,
                        "type": "video",
                        "maxResults": 50,
                        "key": key
                    },
                    timeout=25
                )

                response.raise_for_status()

                for item in response.json().get("items", []):
                    video_id = item["id"]["videoId"]
                    snippet = item["snippet"]
                    title = snippet["title"]
                    channel = snippet["channelTitle"]

                    if self.exclude_var.get():
                        if self.is_excluded(title):
                            continue

                    score = self.official_score(title, channel)

                    if self.official_var.get() and score == 0:
                        continue

                    found[video_id] = {
                        "title": title,
                        "channel": channel,
                        "url": (
                            "https://www.youtube.com/watch?v="
                            + video_id
                        ),
                        "score": score
                    }

            videos = list(found.items())[:amount]

            details_map = {}

            for start in range(0, len(videos), 50):
                batch = videos[start:start + 50]
                ids = ",".join(video_id for video_id, _ in batch)

                response = requests.get(
                    "https://www.googleapis.com/youtube/v3/videos",
                    params={
                        "part": "contentDetails",
                        "id": ids,
                        "key": key
                    },
                    timeout=25
                )

                response.raise_for_status()

                for video in response.json().get("items", []):
                    details_map[video["id"]] = duration_seconds(
                        video["contentDetails"]["duration"]
                    )

            results = []

            for video_id, item in videos:
                seconds = details_map.get(video_id, 0)

                if seconds == 0:
                    continue

                # Avoid unusually long uploads.
                if self.exclude_var.get() and seconds > 900:
                    continue

                if "official audio" in item["title"].lower():
                    upload_type = "Official Audio"
                elif "official music video" in item["title"].lower():
                    upload_type = "Official Music Video"
                elif "official video" in item["title"].lower():
                    upload_type = "Official Video"
                elif "topic" in item["channel"].lower():
                    upload_type = "Artist Topic"
                else:
                    upload_type = "Other"

                item["duration"] = format_duration(seconds)
                item["type"] = upload_type
                results.append(item)

            if self.official_var.get():
                results.sort(
                    key=lambda x: x["score"],
                    reverse=True
                )

            self.results = results

            self.root.after(0, self.display_results)
            self.set_status(
                f"Found {len(results)} tracks in {genre}."
            )

        except requests.RequestException as error:
            self.root.after(
                0,
                lambda: messagebox.showerror(
                    "YouTube API error", str(error)
                )
            )
            self.set_status("Search failed.")

    def clear_results(self):
        self.table.delete(*self.table.get_children())

    def display_results(self):
        self.clear_results()

        for index, item in enumerate(self.results):
            self.table.insert(
                "", "end", iid=str(index),
                values=(
                    item["title"],
                    item["channel"],
                    item["duration"],
                    item["type"],
                    item["url"]
                )
            )

    def select_all(self):
        self.table.selection_set(
            self.table.get_children()
        )

    def clear_selection(self):
        self.table.selection_remove(
            self.table.selection()
        )

    def open_selected(self):
        selected = self.table.selection()

        if not selected:
            messagebox.showinfo(
                "Select a track",
                "Select a track first."
            )
            return

        item = self.results[int(selected[0])]
        webbrowser.open(item["url"])

    # ------------------------------------------------------------------
    # NEW: download selected tracks from YouTube and convert to MP3
    # ------------------------------------------------------------------
    def download_selected(self):
        selected = self.table.selection()

        if not selected:
            messagebox.showinfo(
                "Select tracks",
                "Select one or more tracks in the table first."
            )
            return

        if importlib.util.find_spec("yt_dlp") is None:
            messagebox.showerror(
                "yt-dlp missing",
                "Install it first:\n\npip install yt-dlp"
            )
            return

        if not FFMPEG.exists() and shutil.which("ffmpeg") is None:
            messagebox.showerror(
                "FFmpeg missing",
                "Put ffmpeg.exe beside party_collector.py."
            )
            return

        items = [self.results[int(i)] for i in selected]

        self.download_btn.state(["disabled"])

        threading.Thread(
            target=self.download_files,
            args=(items,),
            daemon=True
        ).start()

    def set_progress(self, track_pct, overall_value, detail):
        def apply():
            self.track_progress.configure(value=track_pct)
            self.progress.configure(value=overall_value)
            self.detail.set(detail)

        self.root.after(0, apply)

    def download_files(self, items):
        folder = Path(self.output.get()) / self.genre.get()
        folder.mkdir(parents=True, exist_ok=True)

        total = len(items)

        self.root.after(
            0,
            lambda: self.progress.configure(
                maximum=total * 100, value=0
            )
        )

        pct_re = re.compile(r"\[download\]\s+([\d.]+)%")
        speed_re = re.compile(r"at\s+(\S+/s)")
        eta_re = re.compile(r"ETA\s+(\S+)")

        failed = []

        for number, item in enumerate(items, start=1):
            base = (number - 1) * 100

            self.set_status(
                f"Downloading {number}/{total}: {item['title']}"
            )
            self.set_progress(0, base, "Starting...")

            cmd = [
                sys.executable, "-m", "yt_dlp",
                "-f", "bestaudio/best",
                "-x",
                "--audio-format", "mp3",
                "--audio-quality", "0",
                "--embed-metadata",
                "--no-playlist",
                "--restrict-filenames",
                "--newline",
                "-o", str(folder / "%(title)s.%(ext)s"),
            ]

            if FFMPEG.exists():
                cmd += ["--ffmpeg-location", str(FFMPEG)]

            cmd.append(item["url"])

            tail = []

            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=NO_WINDOW
                )

                for line in proc.stdout:
                    line = line.strip()
                    if not line:
                        continue

                    tail.append(line)
                    tail = tail[-15:]

                    match = pct_re.search(line)

                    if match:
                        pct = float(match.group(1))
                        speed = speed_re.search(line)
                        eta = eta_re.search(line)

                        detail = f"{pct:.1f}%"
                        if speed:
                            detail += f"   |   {speed.group(1)}"
                        if eta:
                            detail += f"   |   ETA {eta.group(1)}"

                        self.set_progress(pct, base + pct, detail)

                    elif "[ExtractAudio]" in line:
                        self.set_progress(
                            100, base + 99, "Converting to MP3..."
                        )

                proc.wait()

                if proc.returncode != 0:
                    raise RuntimeError(
                        f"yt-dlp exited with code {proc.returncode}"
                    )

                self.set_progress(100, base + 100, "Done")

            except Exception as error:
                print(
                    f"Download failed: {item['title']}: {error}\n"
                    + "\n".join(tail)
                )
                failed.append(item["title"])
                self.set_progress(0, base + 100, "Failed")

        done = total - len(failed)
        self.set_status(f"Downloaded {done}/{total} tracks.")
        self.root.after(0, lambda: self.detail.set(""))

        def finish():
            self.download_btn.state(["!disabled"])
            message = f"{done} track(s) saved to:\n{folder}"
            if failed:
                message += "\n\nFailed:\n" + "\n".join(failed[:10])
            messagebox.showinfo("Finished", message)

        self.root.after(0, finish)

    # ------------------------------------------------------------------

    def import_audio(self):
        if not FFMPEG.exists():
            messagebox.showerror(
                "FFmpeg missing",
                "Put ffmpeg.exe beside party_collector.py."
            )
            return

        files = filedialog.askopenfilenames(
            title="Select audio files you own or may convert",
            filetypes=[
                ("Audio files", "*.mp3 *.wav *.m4a *.flac *.aac *.ogg"),
                ("All files", "*.*")
            ]
        )

        if not files:
            return

        threading.Thread(
            target=self.convert_files,
            args=(files,),
            daemon=True
        ).start()

    def convert_files(self, files):
        folder = Path(self.output.get()) / self.genre.get()
        folder.mkdir(parents=True, exist_ok=True)

        self.root.after(
            0,
            lambda: self.progress.configure(
                maximum=len(files), value=0
            )
        )

        for number, file in enumerate(files, start=1):
            source = Path(file)
            destination = folder / (source.stem + ".mp3")

            self.set_status(
                f"Converting {number}/{len(files)}: {source.name}"
            )

            try:
                subprocess.run(
                    [
                        str(FFMPEG),
                        "-y",
                        "-i", str(source),
                        "-vn",
                        "-codec:a", "libmp3lame",
                        "-b:a", "192k",
                        str(destination)
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=NO_WINDOW
                )

            except Exception as error:
                print(f"Conversion failed: {source.name}: {error}")

            self.root.after(
                0,
                lambda n=number: self.progress.configure(value=n)
            )

        self.set_status(
            f"Finished processing {len(files)} files."
        )

        self.root.after(
            0,
            lambda: messagebox.showinfo(
                "Finished",
                f"Your converted files are in:\n{folder}"
            )
        )


# ======================================================================
# BULK LIST IMPORT  (new feature)
# Paste/load a big list of songs -> sort by genre -> find on YouTube ->
# download audio only -> MP3 -> skip anything you already have.
# ======================================================================

INDEX_NAME = "library_index.json"
MIN_SECONDS = 60
MAX_SECONDS = 600

VERSION_WORDS = (
    "remix", "acoustic", "live", "instrumental", "cover", "slowed",
    "sped", "reverb", "nightcore", "karaoke", "vip", "flip",
    "bootleg", "mashup", "rework", "refix"
)
NOISE_WORDS = {
    "official", "audio", "video", "lyrics", "lyric", "visualizer",
    "visualiser", "hd", "hq", "4k", "explicit", "oficial", "topic",
    "vevo", "mv"
}
STOP_WORDS = {"the", "a", "an", "of", "and", "feat", "ft", "featuring", "x", "vs"}

BULK_EXCLUDE = EXCLUDE + [
    "8d audio", "type beat", "tutorial", "behind the scenes",
    "interview", "trailer", "teaser", "#shorts", "1 hour",
    "hour loop", "slowed", "sped up", "speed up", "nightcore"
]

SEP_RE = re.compile(r"\s+[-–—−]\s+")
HEADING_SKIP_RE = re.compile(
    r"^(here|sure|below|these|this|i |note|enjoy|let me|hope|total|"
    r"certainly|absolutely|okay|ok )", re.I
)
HEADING_TAIL_RE = re.compile(
    r"\s+(songs|tracks|hits|music|playlist|list|vibes?)$", re.I
)


class CancelledDownload(Exception):
    pass


# ---------------------------- text helpers ----------------------------

def strip_accents(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(c)
    )


def split_versions(text):
    low = strip_accents(text).lower()
    found = {w for w in VERSION_WORDS if re.search(rf"\b{w}\b", low)}
    if re.search(r"\bspeed(?:ed)?\s*up\b", low):
        found.add("sped")
    return frozenset(found)


def clean_tokens(text):
    t = strip_accents(text or "").lower()
    t = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", t)        # drop (...) [...] {...}
    t = re.split(r"\b(?:feat|ft|featuring)\b\.?", t)[0]  # drop featured artists
    t = t.replace("&", " and ")
    t = re.sub(r"[^\w\s]|_", " ", t)
    return [
        w for w in t.split()
        if w not in STOP_WORDS
        and w not in NOISE_WORDS
        and w not in VERSION_WORDS
    ]


def make_wanted(artist, title):
    """Build the 'fingerprint' of a song used for duplicate detection."""
    a_list = clean_tokens(artist)
    t_list = clean_tokens(title)
    A, T = frozenset(a_list), frozenset(t_list)
    both = A | T
    return {
        "artist": artist,
        "title": title,
        "A": A,
        "T": T,
        "all": both,
        "ver": split_versions(f"{artist} {title}"),
        "tstr": " ".join(t_list),
        "sorted": " ".join(sorted(both)),
        "split": bool(A and T),
    }


def similar(a, b, threshold):
    if not a or not b:
        return False
    sm = difflib.SequenceMatcher(None, a, b)
    if sm.real_quick_ratio() < threshold or sm.quick_ratio() < threshold:
        return False
    return sm.ratio() >= threshold


def is_same(q, e):
    """Return a reason string if q and e are the same song, else None."""
    if q["ver"] != e["ver"]:          # remix / live / acoustic etc. differ
        return None
    if not q["all"] or not e["all"]:
        return None
    if q["all"] == e["all"]:
        return "same song"
    if q["split"] and e["split"] and (q["A"] & e["A"]):
        if q["T"] == e["T"]:
            return "same title + artist"
        if similar(q["tstr"], e["tstr"], 0.92):
            return "near-identical title, same artist"
    if similar(q["sorted"], e["sorted"], 0.94):
        return "near-identical name"
    return None


def split_artist_title(text):
    parts = SEP_RE.split(text.strip(), maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return "", text.strip()


def safe_filename(artist, title):
    name = f"{artist} - {title}" if artist else title
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:150] or "untitled"


def safe_folder(genre):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", genre or "").strip(" .")
    return name or "Unsorted"


def canonical_genre(text, default="Unsorted"):
    g = re.sub(r"[*_#`:=~]+", " ", text or "")
    g = re.sub(r"^\W*\d+[.)]\s*", "", g.strip())
    g = HEADING_TAIL_RE.sub("", g.strip()).strip(" -–—")
    g = re.sub(r"\s+", " ", g).strip()
    if not g:
        return default
    squash = lambda s: re.sub(r"\W", "", s.lower())
    for known in GENRES + ["Unsorted"]:
        if squash(known) == squash(g):
            return known
    return g.title() if (g.islower() or g.isupper()) else g


# ---------------------------- list parsing ----------------------------

def parse_song_list(text, default_genre="Unsorted"):
    """
    Understands:
      ## Afrobeats / **Afrobeats** / Afrobeats:      -> genre headings
      1. Artist - Title / • Artist – Title            -> songs
      Artist - Title | Genre                          -> inline genre
      Artist <TAB> Title <TAB> Genre                  -> spreadsheet paste
    """
    rows = []
    current = default_genre

    for raw in text.splitlines():
        line = raw.strip()
        if not line or re.fullmatch(r"[=\-_*~\s]{3,}", line):
            continue

        heading = None
        for pattern in (
            r"^#{1,6}\s*(.+?)\s*#*$",
            r"^\*\*(.+?)\*\*\s*:?$",
            r"^[=\-_*~]{2,}\s*(.+?)\s*[=\-_*~]{2,}$",
        ):
            m = re.match(pattern, line)
            if m:
                candidate = m.group(1).strip()
                if pattern.startswith("^#") or not SEP_RE.search(candidate):
                    heading = candidate
                else:
                    line = candidate  # bold song line, not a heading
                break

        if heading is not None:
            if not HEADING_SKIP_RE.match(heading) and len(heading) <= 40:
                current = canonical_genre(heading, default_genre)
            continue

        line = re.sub(
            r"^\s*(?:[-*•▪●‣►]+|\d{1,4}[.)]|\(\d{1,4}\))\s+", "", line
        )
        line = line.replace("**", "").replace("__", "").strip()

        if line.endswith(":") and not SEP_RE.search(line):
            h = line.rstrip(":").strip()
            if not HEADING_SKIP_RE.match(h) and len(h) <= 40:
                current = canonical_genre(h, default_genre)
            continue

        if len(line) > 140:
            continue  # prose, not a song

        line = re.sub(r"\s*[\(\[]\s*(?:19|20)\d{2}\s*[\)\]]\s*$", "", line)

        genre = current
        artist = title = ""
        if "\t" in line or "|" in line:
            parts = [p.strip() for p in re.split(r"\t|\|", line) if p.strip()]
        elif not SEP_RE.search(line) and line.count(",") == 2:
            parts = [p.strip() for p in line.split(",") if p.strip()]  # CSV
        else:
            parts = [line]

        if len(parts) >= 2 and not SEP_RE.search(parts[0]):
            artist, title = parts[0], parts[1]
            if len(parts) > 2:
                genre = canonical_genre(parts[2], current)
        else:
            if len(parts) >= 2:
                genre = canonical_genre(parts[1], current)
            song = parts[0] if parts else line
            if SEP_RE.search(song):
                artist, title = split_artist_title(song)
            elif song[:1] in "\"“'‘" and re.search(r"\s+by\s+", song, re.I):
                title, artist = re.split(r"\s+by\s+", song, maxsplit=1,
                                         flags=re.I)
            else:
                title = song

        strip_q = "\"“”‘’' "
        artist, title = artist.strip(strip_q), title.strip(strip_q)
        if not title:
            continue

        rows.append({
            "artist": artist, "title": title, "genre": genre,
            "status": "Pending", "detail": "", "result": "",
            "url": "", "file": ""
        })

    return rows


# ------------------------- duplicate library --------------------------

class Library:
    """
    Every MP3 already under the music folder + songs claimed during this
    run. Thread-safe. Checks: same words, same title+artist, near-identical
    names, same YouTube video ID. Versions (remix / live / acoustic ...)
    are treated as different songs.
    """

    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.RLock()
        self.entries = {}
        self.token_index = defaultdict(set)
        self.video_ids = {}
        self.next_id = 1
        self.index_path = self.root / INDEX_NAME
        self.unsaved = 0

    def _register(self, w, path=None, video_id=None, state="done", size=0,
                  label=None):
        eid = self.next_id
        self.next_id += 1
        self.entries[eid] = {
            "id": eid, "path": path, "video_id": video_id,
            "w": w, "state": state, "size": size, "label": label
        }
        for tok in w["all"]:
            self.token_index[tok].add(eid)
        if video_id:
            self.video_ids[video_id] = eid
        return eid

    def _remove(self, eid):
        e = self.entries.pop(eid, None)
        if not e:
            return
        for tok in e["w"]["all"]:
            self.token_index[tok].discard(eid)
        vid = e["video_id"]
        if vid and self.video_ids.get(vid) == eid:
            del self.video_ids[vid]

    def load(self, exclude=None, exts=(".mp3",)):
        indexed = {}
        if self.index_path.exists():
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                for item in data.get("entries", []):
                    indexed[item.get("path")] = item
            except Exception:
                pass

        count = 0
        if not self.root.exists():
            return 0

        with self.lock:
            for p in self.root.rglob("*"):
                if not p.is_file() or p.suffix.lower() not in exts:
                    continue
                if exclude is not None:
                    try:
                        p.relative_to(exclude)
                        continue
                    except ValueError:
                        pass
                rel = p.relative_to(self.root).as_posix()
                item = indexed.get(rel)
                if item and item.get("title"):
                    artist, title = item.get("artist", ""), item["title"]
                    vid = item.get("video_id")
                else:
                    artist, title = split_artist_title(
                        p.stem.replace("_", " ")
                    )
                    vid = None
                try:
                    size = p.stat().st_size
                except OSError:
                    size = 0
                self._register(make_wanted(artist, title), rel, vid,
                               size=size)
                count += 1
        return count

    def find_duplicate(self, w, ignore=None):
        if not w["all"]:
            return None
        with self.lock:
            need = min(2, len(w["all"]))
            counts = Counter()
            for tok in w["all"]:
                for eid in self.token_index.get(tok, ()):
                    counts[eid] += 1
            for eid, c in counts.items():
                if c < need or eid == ignore:
                    continue
                e = self.entries[eid]
                why = is_same(w, e["w"])
                if why:
                    where = (
                        e["path"] if e["state"] == "done"
                        else (e.get("label") or "an earlier line in this list")
                    )
                    return f"{why} -> {where}"
        return None

    def claim_name(self, w, label=None):
        """Atomically: if not a duplicate, reserve it. -> (id, reason)."""
        with self.lock:
            reason = self.find_duplicate(w)
            if reason:
                return None, reason
            return self._register(w, state="pending", label=label), None

    def claim_video(self, eid, video_id, cand_title):
        with self.lock:
            other = self.video_ids.get(video_id)
            if other is not None and other != eid:
                e = self.entries[other]
                return f"same YouTube video already used -> {e['path'] or 'earlier line'}"
            why = self.find_duplicate(make_wanted("", cand_title), ignore=eid)
            if why:
                return f"YouTube title matches a song you have ({why})"
            self.entries[eid]["video_id"] = video_id
            self.video_ids[video_id] = eid
            return None

    def clear_video(self, eid):
        with self.lock:
            e = self.entries.get(eid)
            if e and e["video_id"]:
                if self.video_ids.get(e["video_id"]) == eid:
                    del self.video_ids[e["video_id"]]
                e["video_id"] = None

    def commit(self, eid, rel_path):
        with self.lock:
            e = self.entries[eid]
            e["path"], e["state"] = rel_path, "done"
            self.unsaved += 1
            if self.unsaved >= 5:
                self.save()

    def release(self, eid):
        with self.lock:
            self._remove(eid)

    def find_duplicate_files(self):
        """
        Group the MP3s that are the same song. Returns a list of
        (keep_id, [(duplicate_id, reason), ...]). The keeper is the cleanest
        filename, then the biggest file (usually the better quality).
        """
        with self.lock:
            ids = [
                eid for eid, e in self.entries.items()
                if e["state"] == "done" and e["path"]
            ]

            def quality(eid):
                e = self.entries[eid]
                stem = Path(e["path"]).stem
                messy = bool(re.search(
                    r"official|video|lyrics?|audio|visuali[sz]er|_",
                    stem, re.I
                ))
                return (not messy, e["w"]["split"], e.get("size", 0), -len(stem))

            ids.sort(key=quality, reverse=True)

            taken, result = set(), []
            for eid in ids:
                if eid in taken:
                    continue
                taken.add(eid)
                w = self.entries[eid]["w"]
                if not w["all"]:
                    continue
                need = min(2, len(w["all"]))
                counts = Counter()
                for tok in w["all"]:
                    for other in self.token_index.get(tok, ()):
                        counts[other] += 1

                dups = []
                for other, c in counts.items():
                    if other in taken or c < need:
                        continue
                    oe = self.entries[other]
                    if oe["state"] != "done" or not oe["path"]:
                        continue
                    why = is_same(w, oe["w"])
                    if why:
                        dups.append((other, why))
                        taken.add(other)
                if dups:
                    result.append((eid, dups))
            return result

    def save(self):
        with self.lock:
            self.unsaved = 0
            items = [
                {
                    "path": e["path"],
                    "artist": e["w"]["artist"],
                    "title": e["w"]["title"],
                    "video_id": e["video_id"],
                }
                for e in self.entries.values()
                if e["state"] == "done" and e["path"]
            ]
            try:
                self.root.mkdir(parents=True, exist_ok=True)
                tmp = self.index_path.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps({"entries": items}, indent=1,
                               ensure_ascii=False),
                    encoding="utf-8"
                )
                tmp.replace(self.index_path)
            except Exception as error:
                print(f"Could not save library index: {error}")


# ------------------------ YouTube search / pick ------------------------

def search_youtube(query, count=8):
    import yt_dlp
    opts = {
        "quiet": True, "no_warnings": True, "extract_flat": True,
        "skip_download": True, "socket_timeout": 20,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{count}:{query}", download=False)
    return [e for e in (info or {}).get("entries", []) if e]


def rank_candidates(w, entries):
    ranked = []

    for e in entries:
        vid = e.get("id")
        ctitle = e.get("title") or ""
        channel = e.get("channel") or e.get("uploader") or ""
        dur = e.get("duration") or 0
        low = ctitle.lower()

        if not vid or not ctitle:
            continue
        if any(x in low for x in BULK_EXCLUDE):
            continue
        if dur and (dur < MIN_SECONDS or dur > MAX_SECONDS):
            continue
        if split_versions(ctitle) != w["ver"]:
            continue

        ctoks = set(clean_tokens(ctitle))
        chtoks = set(clean_tokens(channel))

        cov_t = 1.0
        if w["T"]:
            cov_t = len(w["T"] & ctoks) / len(w["T"])
            if cov_t < 0.8:
                continue

        if w["split"]:
            need = max(1, math.ceil(len(w["A"]) * 0.6))
            if len(w["A"] & (ctoks | chtoks)) < need:
                continue

        chlow = channel.lower()
        score = 20 * cov_t

        if "official audio" in low:
            score += 12
        elif re.search(r"[\(\[]\s*audio\s*[\)\]]", low):
            score += 8
        if "topic" in chlow:
            score += 10
        if "official video" in low or "official music video" in low:
            score += 5
        if "lyric" in low:
            score += 3
        if "vevo" in chlow:
            score += 4
        if w["A"] & chtoks:
            score += 4
        if 120 <= dur <= 420:
            score += 3

        views = e.get("view_count") or 0
        score += min(3.0, math.log10(views + 1) / 3)

        extras = ctoks - w["all"]
        score -= min(6.0, 0.7 * len(extras))

        ranked.append({
            "id": vid,
            "title": ctitle,
            "channel": channel,
            "duration": dur,
            "score": score,
            "url": f"https://www.youtube.com/watch?v={vid}",
        })

    ranked.sort(key=lambda c: c["score"], reverse=True)
    return ranked


class BulkImporter(tk.Toplevel):
    def __init__(self, root, app):
        super().__init__(root)
        self.app = app
        self.title("Bulk List Import")
        self.geometry("1100x800")
        self.minsize(900, 620)

        self.rows = []
        self.msg_queue = queue.Queue()
        self.cancel = threading.Event()
        self.running = False
        self.closed = False

        self.default_genre = tk.StringVar(value="Unsorted")
        self.workers = tk.IntVar(value=3)
        self.status = tk.StringVar(
            value="Paste your list (or load a file), then click PREVIEW."
        )
        self.summary = tk.StringVar(value="")

        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.poll_queue)

    # ---------------------------- UI ----------------------------

    def build_ui(self):
        main = ttk.Frame(self, padding=14)
        main.pack(fill="both", expand=True)

        ttk.Label(
            main, text="BULK LIST IMPORT",
            font=("Segoe UI", 18, "bold")
        ).pack(anchor="w")

        dest = ttk.Frame(main)
        dest.pack(anchor="w", pady=(0, 8))
        ttk.Label(dest, text="Saving to (genre subfolders):  ").pack(side="left")
        ttk.Label(dest, textvariable=self.app.output).pack(side="left")

        box = ttk.LabelFrame(main, text="Paste your song list", padding=8)
        box.pack(fill="x")

        self.text = tk.Text(box, height=9, wrap="none", undo=True)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.text.bind(
            "<Control-a>",
            lambda e: (self.text.tag_add("sel", "1.0", "end"), "break")[1]
        )

        ttk.Label(
            main,
            text=(
                "Format: one 'Artist - Title' per line. Put genre headings "
                "like '## Afrobeats' above groups, or add '| Genre' at the "
                "end of a line. Lines with no genre use the default below."
            ),
            wraplength=1050
        ).pack(anchor="w", pady=(4, 6))

        options = ttk.Frame(main)
        options.pack(fill="x")

        ttk.Button(
            options, text="Load file...", command=self.load_file
        ).pack(side="left")
        ttk.Button(
            options, text="Clear", command=self.clear_all
        ).pack(side="left", padx=5)

        ttk.Label(options, text="Default genre").pack(side="left", padx=(20, 4))
        ttk.Combobox(
            options, textvariable=self.default_genre,
            values=GENRES + ["Unsorted"], width=20
        ).pack(side="left")

        ttk.Label(options, text="Parallel downloads").pack(side="left", padx=(20, 4))
        ttk.Spinbox(
            options, from_=1, to=5, width=4, textvariable=self.workers
        ).pack(side="left")

        actions = ttk.Frame(main)
        actions.pack(fill="x", pady=8)

        self.preview_btn = ttk.Button(
            actions, text="PREVIEW (check list + duplicates)",
            command=self.preview
        )
        self.preview_btn.pack(side="left")

        self.start_btn = ttk.Button(
            actions, text="START DOWNLOADING", command=self.start
        )
        self.start_btn.pack(side="left", padx=8)

        self.stop_btn = ttk.Button(
            actions, text="STOP", command=self.stop, state="disabled"
        )
        self.stop_btn.pack(side="left")

        self.dedupe_btn = ttk.Button(
            actions, text="DELETE DUPLICATES IN MY LIBRARY",
            command=self.remove_duplicates
        )
        self.dedupe_btn.pack(side="right")

        frame = ttk.LabelFrame(main, text="Songs", padding=6)
        frame.pack(fill="both", expand=True)

        columns = ("n", "artist", "title", "genre", "status", "detail")
        self.table = ttk.Treeview(frame, columns=columns, show="headings")

        spec = {
            "n": ("#", 45), "artist": ("Artist", 190),
            "title": ("Title", 250), "genre": ("Genre", 120),
            "status": ("Status", 160), "detail": ("Details", 300),
        }
        for col, (label, width) in spec.items():
            self.table.heading(col, text=label)
            self.table.column(col, width=width, anchor="w")

        self.table.tag_configure("ok", foreground="#1a7f37")
        self.table.tag_configure("skip", foreground="#888888")
        self.table.tag_configure("fail", foreground="#b42318")
        self.table.tag_configure("work", foreground="#0b69c7")

        tsb = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=tsb.set)
        self.table.pack(side="left", fill="both", expand=True)
        tsb.pack(side="right", fill="y")

        self.progress = ttk.Progressbar(main, mode="determinate")
        self.progress.pack(fill="x", pady=(8, 3))

        ttk.Label(
            main, textvariable=self.status, font=("Segoe UI", 10, "bold")
        ).pack(anchor="w")
        ttk.Label(main, textvariable=self.summary).pack(anchor="w")

    # -------------------------- helpers --------------------------

    def dest_root(self):
        return Path(self.app.output.get())

    def read_rows(self):
        text = self.text.get("1.0", "end")
        default = canonical_genre(self.default_genre.get(), "Unsorted")
        return parse_song_list(text, default)

    def load_file(self):
        path = filedialog.askopenfilename(
            title="Select your song list",
            filetypes=[
                ("Text / CSV / Markdown", "*.txt *.csv *.md *.tsv"),
                ("All files", "*.*")
            ]
        )
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        except Exception as error:
            messagebox.showerror("Could not read file", str(error))
            return
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)

    def clear_all(self):
        if self.running:
            return
        self.text.delete("1.0", "end")
        self.table.delete(*self.table.get_children())
        self.rows = []
        self.summary.set("")
        self.status.set("Paste your list (or load a file), then click PREVIEW.")

    def tag_for(self, row):
        result = row.get("result", "")
        status = row.get("status", "")
        if result == "downloaded":
            return "ok"
        if result in ("skipped", "cancelled") or status.startswith("Duplicate"):
            return "skip"
        if result in ("failed", "notfound"):
            return "fail"
        if status.startswith(("Search", "Download", "Convert")):
            return "work"
        return ""

    def fill_table(self):
        self.table.delete(*self.table.get_children())
        for i, row in enumerate(self.rows):
            self.table.insert(
                "", "end", iid=str(i),
                values=(i + 1, row["artist"], row["title"], row["genre"],
                        row["status"], row["detail"]),
                tags=(self.tag_for(row),)
            )

    def refresh_row(self, i):
        iid = str(i)
        if not self.table.exists(iid):
            return
        row = self.rows[i]
        self.table.item(
            iid,
            values=(i + 1, row["artist"], row["title"], row["genre"],
                    row["status"], row["detail"]),
            tags=(self.tag_for(row),)
        )

    def genre_summary(self, rows):
        counts = Counter(r["genre"] for r in rows)
        return "   ".join(f"{g}: {n}" for g, n in counts.most_common(8))

    # ------------------------- preview -------------------------

    def preview(self):
        if self.running:
            return

        rows = self.read_rows()
        if not rows:
            messagebox.showinfo("Nothing found", "No songs found in the list.")
            return

        self.config(cursor="watch")
        self.update_idletasks()

        library = Library(self.dest_root())
        have = library.load()

        ready = dupes = 0
        for row in rows:
            w = make_wanted(row["artist"], row["title"])
            _, reason = library.claim_name(w)
            if reason:
                row["status"], row["detail"] = "Duplicate", reason
                row["result"] = "skipped"
                dupes += 1
            else:
                row["status"] = "Ready"
                ready += 1

        self.config(cursor="")
        self.rows = rows
        self.fill_table()

        self.status.set(
            f"{len(rows)} songs found  |  {ready} new  |  {dupes} duplicates "
            f"(already in your {have} MP3s or repeated in the list)"
        )
        self.summary.set(self.genre_summary(rows))

    # -------------------------- start / stop --------------------------

    def start(self):
        if self.running:
            return

        rows = self.read_rows()
        if not rows:
            messagebox.showinfo("Nothing found", "No songs found in the list.")
            return

        if len(rows) >= 100:
            if not messagebox.askyesno(
                "Big list",
                f"{len(rows)} songs will take a while.\n\n"
                "You can press STOP any time and run the same list again "
                "later: finished songs are skipped automatically.\n\nStart?"
            ):
                return

        try:
            workers = max(1, min(5, int(self.workers.get())))
        except Exception:
            workers = 3

        self.rows = rows
        self.fill_table()
        self.cancel.clear()
        self.running = True
        self.preview_btn.state(["disabled"])
        self.start_btn.state(["disabled"])
        self.stop_btn.state(["!disabled"])
        self.progress.configure(maximum=len(rows), value=0)
        self.status.set("Starting...")

        threading.Thread(
            target=self.run_batch, args=(rows, workers), daemon=True
        ).start()

    def stop(self):
        if self.running:
            self.cancel.set()
            self.status.set("Stopping... finishing current tracks.")

    def on_close(self):
        if self.running:
            if not messagebox.askyesno(
                "Still running", "Stop the import and close this window?"
            ):
                return
            self.cancel.set()
        self.closed = True
        self.app.bulk_win = None
        self.destroy()

    # ---------------------- delete duplicates ----------------------

    def remove_duplicates(self):
        if self.running:
            return

        root = self.dest_root()
        self.config(cursor="watch")
        self.update_idletasks()

        library = Library(root)
        total_files = library.load()
        groups = library.find_duplicate_files()
        self.config(cursor="")

        if not groups:
            messagebox.showinfo(
                "No duplicates",
                f"Checked {total_files} MP3s. No duplicates found.",
                parent=self
            )
            return

        count = sum(len(d) for _, d in groups)
        lines = []
        for keep, dups in groups[:10]:
            lines.append("KEEP:   " + library.entries[keep]["path"])
            for did, _ in dups:
                lines.append("DELETE: " + library.entries[did]["path"])
        if len(groups) > 10:
            lines.append(f"... and {len(groups) - 10} more groups")

        if not messagebox.askyesno(
            "Delete duplicates?",
            f"Found {count} duplicate files in {len(groups)} songs "
            f"(checked {total_files} MP3s).\n\n"
            + "\n".join(lines)
            + "\n\nThe best copy of each song is kept. "
              "Delete the rest PERMANENTLY? This cannot be undone.",
            parent=self
        ):
            return

        deleted, log = 0, []
        for keep, dups in groups:
            keep_path = root / library.entries[keep]["path"]
            if not keep_path.exists():
                continue
            for did, why in dups:
                dup_rel = library.entries[did]["path"]
                dup_path = root / dup_rel
                try:
                    if dup_path.resolve() == keep_path.resolve():
                        continue
                    dup_path.unlink()
                    library._remove(did)
                    deleted += 1
                    log.append(
                        f"deleted {dup_rel}  (kept {library.entries[keep]['path']}; {why})"
                    )
                except Exception as error:
                    log.append(f"FAILED {dup_rel}: {error}")

        library.save()

        try:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            (root / f"duplicates_removed_{stamp}.txt").write_text(
                "\n".join(log), encoding="utf-8"
            )
        except Exception:
            pass

        self.status.set(f"Deleted {deleted} duplicate files.")
        messagebox.showinfo(
            "Done", f"Deleted {deleted} duplicate files.", parent=self
        )

    # -------------------------- worker side --------------------------

    def post(self, *msg):
        self.msg_queue.put(msg)

    def run_batch(self, rows, workers):
        root = self.dest_root()
        root.mkdir(parents=True, exist_ok=True)

        library = Library(root)
        library.load()

        total = len(rows)
        counts = Counter()
        finished = 0

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(self.process_row, i, rows[i], library, root)
                for i in range(total)
            ]
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as error:
                    print(f"Worker error: {error}")
                finished += 1
                counts = Counter(r["result"] for r in rows if r["result"])
                self.post("overall", finished, total, dict(counts))

        library.save()

        report = ""
        try:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            report_path = root / f"bulk_report_{stamp}.csv"
            with open(report_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(
                    ["#", "artist", "title", "genre", "result",
                     "details", "youtube_url", "file"]
                )
                for n, r in enumerate(rows, 1):
                    writer.writerow(
                        [n, r["artist"], r["title"], r["genre"],
                         r["result"] or r["status"], r["detail"],
                         r["url"], r["file"]]
                    )
            report = str(report_path)
        except Exception as error:
            print(f"Could not write report: {error}")

        self.post("finished", report, dict(counts))

    def finish_row(self, i, row, result, status, detail="", url="", file=""):
        row["result"], row["status"] = result, status
        row["detail"], row["url"], row["file"] = detail, url, file
        self.post("row", i)

    def process_row(self, i, row, library, root):
        if self.cancel.is_set():
            self.finish_row(i, row, "cancelled", "Cancelled")
            return

        entry_id = None
        try:
            w = make_wanted(row["artist"], row["title"])

            # 1) duplicate check BEFORE spending time searching
            entry_id, reason = library.claim_name(w)
            if reason:
                self.finish_row(i, row, "skipped", "Skipped (duplicate)", reason)
                return

            # 2) search YouTube (no API key / quota needed)
            row["status"] = "Searching..."
            self.post("row", i)
            time.sleep(random.uniform(0.2, 0.8))

            base_query = f"{row['artist']} {row['title']}".strip()
            cands = []
            for query in (base_query + " official audio", base_query):
                if self.cancel.is_set():
                    raise CancelledDownload()
                cands = rank_candidates(w, search_youtube(query, 8))
                if cands:
                    break

            if not cands:
                library.release(entry_id)
                entry_id = None
                self.finish_row(
                    i, row, "notfound", "Not found",
                    "No confident match on YouTube"
                )
                return

            folder = root / safe_folder(row["genre"])
            folder.mkdir(parents=True, exist_ok=True)
            base = safe_filename(row["artist"], row["title"])
            target = folder / (base + ".mp3")

            if target.exists():
                library.release(entry_id)
                entry_id = None
                self.finish_row(
                    i, row, "skipped", "Skipped (duplicate)",
                    "file already exists"
                )
                return

            # 3) try the best two candidates
            last_error = ""
            for cand in cands[:2]:
                reason = library.claim_video(entry_id, cand["id"], cand["title"])
                if reason:
                    library.release(entry_id)
                    entry_id = None
                    self.finish_row(
                        i, row, "skipped", "Skipped (duplicate)", reason,
                        cand["url"]
                    )
                    return

                try:
                    self.download_audio(i, row, cand, folder, base)
                    if not target.exists() or target.stat().st_size == 0:
                        raise RuntimeError("MP3 was not created")

                    library.commit(
                        entry_id, target.relative_to(root).as_posix()
                    )
                    entry_id = None
                    self.finish_row(
                        i, row, "downloaded", "Downloaded", cand["title"][:80],
                        cand["url"], target.name
                    )
                    return

                except CancelledDownload:
                    raise
                except Exception as error:
                    last_error = str(error).splitlines()[-1][:150]
                    library.clear_video(entry_id)
                    self.cleanup_partial(folder, base)

            library.release(entry_id)
            entry_id = None
            self.finish_row(i, row, "failed", "Failed", last_error)

        except CancelledDownload:
            if entry_id is not None:
                library.release(entry_id)
            self.cleanup_partial(root / safe_folder(row["genre"]),
                                 safe_filename(row["artist"], row["title"]))
            self.finish_row(i, row, "cancelled", "Cancelled")
        except Exception as error:
            if entry_id is not None:
                library.release(entry_id)
            self.finish_row(
                i, row, "failed", "Failed", str(error).splitlines()[-1][:150]
            )

    @staticmethod
    def cleanup_partial(folder, base):
        try:
            for f in folder.iterdir():
                if f.name.startswith(base + ".") and f.suffix.lower() != ".mp3":
                    f.unlink(missing_ok=True)
        except Exception:
            pass

    def download_audio(self, i, row, cand, folder, base):
        import yt_dlp

        last = {"pct": -10.0}

        def hook(d):
            if self.cancel.is_set():
                raise CancelledDownload()

            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                if total:
                    pct = d.get("downloaded_bytes", 0) / total * 100
                    if pct - last["pct"] >= 5:
                        last["pct"] = pct
                        row["status"] = f"Downloading {pct:.0f}%"
                        self.post("row", i)
            elif d.get("status") == "finished":
                row["status"] = "Converting to MP3..."
                self.post("row", i)

        opts = {
            "format": "bestaudio/best",
            "outtmpl": str(folder / (base.replace("%", "%%") + ".%(ext)s")),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "retries": 3,
            "socket_timeout": 25,
            "progress_hooks": [hook],
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
            "postprocessor_args": {
                "ffmpeg": [
                    "-metadata", f"title={row['title']}",
                    "-metadata", f"artist={row['artist']}",
                    "-metadata", f"genre={row['genre']}",
                ]
            },
        }

        if FFMPEG.exists():
            opts["ffmpeg_location"] = str(FFMPEG)

        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([cand["url"]])

    # ------------------------- UI polling -------------------------

    def poll_queue(self):
        try:
            while True:
                msg = self.msg_queue.get_nowait()
                kind = msg[0]

                if kind == "row":
                    self.refresh_row(msg[1])

                elif kind == "overall":
                    _, done, total, counts = msg
                    self.progress.configure(value=done)
                    self.status.set(f"Processed {done}/{total}")
                    self.summary.set(self.counts_text(counts))

                elif kind == "finished":
                    _, report, counts = msg
                    self.running = False
                    self.preview_btn.state(["!disabled"])
                    self.start_btn.state(["!disabled"])
                    self.stop_btn.state(["disabled"])
                    self.status.set("Finished." if not self.cancel.is_set()
                                    else "Stopped.")
                    self.summary.set(self.counts_text(counts))
                    text = self.counts_text(counts)
                    if report:
                        text += f"\n\nReport saved:\n{report}"
                    messagebox.showinfo("Bulk import finished", text, parent=self)
        except queue.Empty:
            pass

        if not self.closed:
            self.after(100, self.poll_queue)

    @staticmethod
    def counts_text(counts):
        return (
            f"Downloaded: {counts.get('downloaded', 0)}   "
            f"Duplicates skipped: {counts.get('skipped', 0)}   "
            f"Not found: {counts.get('notfound', 0)}   "
            f"Failed: {counts.get('failed', 0)}   "
            f"Cancelled: {counts.get('cancelled', 0)}"
        )


# ======================================================================
# ORGANISE FOLDER  (new feature)
# Pick a folder (e.g. Unsorted) -> detect each song's genre -> create the
# genre folders that don't exist -> move the songs in. Duplicates optional.
# ======================================================================

AUDIO_EXTS = (".mp3", ".m4a", ".flac", ".wav", ".aac", ".ogg", ".wma")

ARTIST_GENRES = {
    "Afrobeats": [
        "Burna Boy", "Wizkid", "Davido", "Rema", "Tems", "Ayra Starr",
        "Fireboy DML", "Omah Lay", "Joeboy", "Kizz Daniel", "Tiwa Savage",
        "Yemi Alade", "Mr Eazi", "Patoranking", "Runtown", "Tekno",
        "CKay", "BNXN", "Buju", "Oxlade", "Victony", "Ruger", "Lojay",
        "Adekunle Gold", "Simi", "2Baba", "P-Square", "Psquare", "D'banj",
        "Flavour", "Olamide", "Asake", "Johnny Drille", "Bayanni",
        "Gabzy", "Pheelz", "Libianca", "Chike", "Mayorkun", "Fela Kuti",
        "Teni", "Reekado Banks", "Falz", "Kcee", "Wande Coal", "Sarkodie",
        "Stonebwoy", "Black Sherif", "King Promise", "Tyla"
    ],
    "Nigerian Street Pop": [
        "Naira Marley", "Zinoleesky", "Mohbad", "Portable", "Seyi Vibez",
        "Shallipopi", "Bella Shmurda", "Rexxie", "Small Doctor", "Lil Kesh",
        "Pasuma", "Jaido P", "Ruger", "Kabex", "Taves", "Barry Jhay"
    ],
    "Amapiano": [
        "Kabza De Small", "DJ Maphorisa", "Focalistic", "Uncle Waffles",
        "Major League DJz", "Tyler ICU", "Young Stunna", "Daliwonga",
        "DJ Stokie", "Musa Keys", "Mellow & Sleazy", "De Mthuda", "Njelic",
        "Vigro Deep", "Mr JazziQ", "Scorpion Kings", "Kelvin Momo",
        "Sha Sha", "Tshwala Bam", "TitoM", "Yuppe", "Felo Le Tee"
    ],
    "Hip-Hop": [
        "Kendrick Lamar", "Drake", "J Cole", "Travis Scott", "Kanye West",
        "Jay-Z", "Eminem", "50 Cent", "Future", "Lil Wayne", "Nicki Minaj",
        "Cardi B", "Megan Thee Stallion", "21 Savage", "Lil Baby", "DaBaby",
        "Tyler, The Creator", "A$AP Rocky", "Nas", "Snoop Dogg", "Dr. Dre",
        "2Pac", "Notorious B.I.G.", "Metro Boomin", "Gunna", "Young Thug",
        "Lil Uzi Vert", "Playboi Carti", "Migos", "Offset", "Lil Durk",
        "Roddy Ricch", "Polo G", "Juice WRLD", "Rod Wave", "Jack Harlow",
        "Yeat", "Ice Spice", "Don Toliver", "Kodak Black", "NBA YoungBoy",
        "Meek Mill", "Rick Ross", "DMX", "Ludacris", "Lil Nas X",
        "Central Cee", "Dave", "Stormzy", "Skepta", "Phyno", "M.I Abaga",
        "Vector", "Ice Prince", "Blaqbonez", "Odumodublvck", "Jeremiah Gyang"
    ],
    "R&B": [
        "SZA", "The Weeknd", "Usher", "Chris Brown", "Beyonce", "Rihanna",
        "Summer Walker", "H.E.R.", "Jhene Aiko", "Brent Faiyaz", "Giveon",
        "Daniel Caesar", "Bryson Tiller", "Miguel", "Alicia Keys", "Ne-Yo",
        "Frank Ocean", "Victoria Monet", "Kehlani", "Ari Lennox",
        "Jorja Smith", "Khalid", "6LACK", "Tink", "Mary J. Blige",
        "Aaliyah", "Brandy", "Monica", "Toni Braxton", "Lucky Daye",
        "Muni Long", "Coco Jones", "Mariah Carey", "Whitney Houston"
    ],
    "Dancehall": [
        "Vybz Kartel", "Popcaan", "Shenseea", "Sean Paul", "Shaggy",
        "Spice", "Beenie Man", "Bounty Killer", "Mavado", "Skillibeng",
        "Masicka", "Alkaline", "Konshens", "Busy Signal", "Dexta Daps",
        "Chronixx", "Koffee", "Tommy Lee Sparta", "Jahmiel", "Intence",
        "Bob Marley", "Damian Marley", "Burning Spear", "Buju Banton"
    ],
    "EDM": [
        "Calvin Harris", "David Guetta", "Martin Garrix", "Avicii",
        "Marshmello", "Tiesto", "Skrillex", "Zedd", "Kygo", "Alan Walker",
        "The Chainsmokers", "Swedish House Mafia", "Diplo", "Deadmau5",
        "Afrojack", "Steve Aoki", "Armin van Buuren", "Hardwell", "Alesso",
        "Illenium", "Kaskade", "Cascada", "Axwell", "Eric Prydz"
    ],
    "House": [
        "Fisher", "Chris Lake", "Disclosure", "Black Coffee", "Keinemusik",
        "Solomun", "Dom Dolla", "John Summit", "Mau P", "Peggy Gou",
        "Purple Disco Machine", "Honey Dijon", "Dennis Ferrer",
        "Kerri Chandler", "Frankie Knuckles", "Masters At Work",
        "Joris Voorn", "Meduza", "Gorgon City", "Duke Dumont"
    ],
    "Reggaeton": [
        "Bad Bunny", "Daddy Yankee", "J Balvin", "Ozuna", "Karol G",
        "Anuel AA", "Maluma", "Rauw Alejandro", "Feid", "Myke Towers",
        "Don Omar", "Wisin & Yandel", "Farruko", "Nicky Jam", "Becky G",
        "Shakira", "Luis Fonsi", "Sech", "Jhay Cortez", "Tito El Bambino"
    ],
    "Gospel": [
        "Nathaniel Bassey", "Sinach", "Mercy Chinwo", "Tope Alabi",
        "Judikay", "Ada Ehi", "Dunsin Oyekan", "Travis Greene",
        "Kirk Franklin", "Tasha Cobbs Leonard", "Maverick City Music",
        "Elevation Worship", "Hillsong Worship", "Hillsong United",
        "Bethel Music", "CeCe Winans", "Israel Houghton", "Don Moen",
        "Chandler Moore", "Frank Edwards", "Steve Crown", "Eben",
        "Victoria Orenze", "Prospa Ochimana", "Folabi Nuel", "Tim Godfrey",
        "Moses Bliss", "Planetshakers", "Chris Tomlin", "Cody Carnes",
        "Phil Thompson", "Gaise Baba", "Mercy Johnson Okojie", "Sunmisola Agbebi"
    ],
}

GENRE_ALIASES = {
    "afrobeats": "Afrobeats", "afrobeat": "Afrobeats", "afropop": "Afrobeats",
    "afrofusion": "Afrobeats", "afroswing": "Afrobeats", "african": "Afrobeats",
    "amapiano": "Amapiano",
    "hiphop": "Hip-Hop", "hiphoprap": "Hip-Hop", "rap": "Hip-Hop",
    "trap": "Hip-Hop", "drill": "Hip-Hop",
    "rb": "R&B", "rnb": "R&B", "rbsoul": "R&B", "soul": "R&B", "randb": "R&B",
    "dancehall": "Dancehall", "reggae": "Dancehall", "ragga": "Dancehall",
    "edm": "EDM", "electronic": "EDM", "dance": "EDM", "electro": "EDM",
    "techno": "EDM", "trance": "EDM", "dubstep": "EDM", "drumandbass": "EDM",
    "house": "House", "deephouse": "House", "afrohouse": "House",
    "techhouse": "House",
    "latin": "Reggaeton", "reggaeton": "Reggaeton", "urbanolatino": "Reggaeton",
    "latinurban": "Reggaeton",
    "gospel": "Gospel", "christian": "Gospel", "contemporarychristian": "Gospel",
    "worship": "Gospel", "praise": "Gospel", "christiangospel": "Gospel",
}
JUNK_GENRES = {
    "other", "unknown", "genre", "none", "music", "various",
    "unclassifiable", "misc", "undefined", "blank"
}


def artist_key(text):
    return " ".join(clean_tokens(text))


def artist_keys(artist):
    """Candidate lookup keys for an artist string, primary artist first."""
    if not artist:
        return []
    keys = []
    full = artist_key(artist)
    if full:
        keys.append(full)
    pieces = re.split(
        r"\s*(?:,|&|/|;|\+|\bx\b|\band\b|\bwith\b|\bfeat\.?|\bft\.?|\bfeaturing\b)\s*",
        strip_accents(artist), flags=re.I
    )
    for piece in pieces:
        k = artist_key(piece)
        if k and k not in keys:
            keys.append(k)
    return keys


BUILTIN_SETS = defaultdict(list)
for _genre, _names in ARTIST_GENRES.items():
    for _name in _names:
        _k = artist_key(_name)
        if _genre not in BUILTIN_SETS[_k]:
            BUILTIN_SETS[_k].append(_genre)
BUILTIN_ARTISTS = {k: v[0] for k, v in BUILTIN_SETS.items()}


def map_genre_name(name):
    """Normalise a genre label. Unknown labels become new genres."""
    if not name:
        return None
    raw = str(name).strip()
    squash = re.sub(r"[^a-z0-9]", "", strip_accents(raw).lower().replace("&", "and"))
    squash = squash.replace("randb", "rb").replace("randb", "rb")
    if squash in ("rbsoul", "randbsoul"):
        return "R&B"
    if squash in ("randb", "rnb", "rb"):
        return "R&B"
    if squash in JUNK_GENRES or not squash:
        return None
    if squash in GENRE_ALIASES:
        return GENRE_ALIASES[squash]
    return canonical_genre(raw, "")  or None


def read_tags(path):
    """Artist/title/genre tags if the optional 'mutagen' package exists."""
    try:
        import mutagen
        f = mutagen.File(str(path), easy=True)
        if not f or not f.tags:
            return {}

        def first(key):
            v = f.tags.get(key)
            if isinstance(v, (list, tuple)):
                v = v[0] if v else ""
            return str(v or "").strip()

        return {
            "artist": first("artist"),
            "title": first("title"),
            "genre": first("genre"),
        }
    except Exception:
        return {}


def parse_filename(path):
    stem = Path(path).stem.replace("_", " ")
    stem = re.sub(r"^\s*\d{1,3}\s*[-.)_]\s*", "", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return split_artist_title(stem)


def itunes_genre(artist, title):
    """Genre from Apple's free search API (no key). None if no good match."""
    term = f"{artist} {title}".strip()
    resp = requests.get(
        "https://itunes.apple.com/search",
        params={"term": term, "media": "music", "entity": "song", "limit": 8},
        timeout=15
    )
    if resp.status_code in (403, 429):
        raise RuntimeError("Apple search is rate limiting you")
    resp.raise_for_status()

    w = make_wanted(artist, title)
    for hit in resp.json().get("results", []):
        htoks = set(clean_tokens(hit.get("trackName", "")))
        atoks = set(clean_tokens(hit.get("artistName", "")))
        pool = htoks if w["split"] else (htoks | atoks)
        if w["T"] and len(w["T"] & pool) / len(w["T"]) < 0.8:
            continue
        if w["split"]:
            need = max(1, math.ceil(len(w["A"]) * 0.6))
            if len(w["A"] & (atoks | htoks)) < need:
                continue
        return hit.get("primaryGenreName")
    return None


UNSORTED_NAMES = {
    "unsorted", "unknown", "misc", "miscellaneous", "new", "other",
    "downloads", "inbox", "to sort", "tosort", "uncategorized"
}
GENRE_NAMES = set(ARTIST_GENRES)


def genre_key(name):
    mapped = map_genre_name(name)
    return re.sub(r"\W", "", (mapped or name or "").lower())


def same_genre(a, b):
    return bool(a) and bool(b) and genre_key(a) == genre_key(b)


def row_kind_of(row):
    if row["dup"]:
        return "dup"
    if not row["genre"]:
        return "unknown"
    if row["current"] and same_genre(row["current"], row["genre"]):
        return "same"
    return "move"


def detect_mode(chosen, dest_root):
    """'library' = fix a whole music folder; 'folder' = sort one pile."""
    if chosen.name.lower() in UNSORTED_NAMES:
        return "folder"
    try:
        if chosen.resolve() == Path(dest_root).resolve():
            return "library"
    except OSError:
        pass
    with_audio = 0
    try:
        for d in chosen.iterdir():
            if d.is_dir() and not d.name.startswith("_"):
                if any(f.suffix.lower() in AUDIO_EXTS
                       for f in d.iterdir() if f.is_file()):
                    with_audio += 1
    except OSError:
        pass
    return "library" if with_audio >= 2 else "folder"


def current_folder(path, root, mode):
    if mode != "library":
        return None
    try:
        rel = Path(path).relative_to(root)
    except ValueError:
        return None
    if len(rel.parts) < 2:
        return None
    top = rel.parts[0]
    return None if top.lower() in UNSORTED_NAMES else top


def decide_genre(row, learned):
    """-> (genre, why). Sorted songs only move when the evidence is strong."""
    cur = row["current"]
    keys = artist_keys(row["artist"])

    counter = Counter()
    for key in keys:
        if key in learned:
            counter = Counter(learned[key])
            break
    if cur and counter.get(cur, 0) > 0:
        counter[cur] -= 1                      # don't let a song vote for itself
    counter = +counter
    n = sum(counter.values())
    top, topn = counter.most_common(1)[0] if n else (None, 0)
    builtin = next((BUILTIN_SETS[k] for k in keys if k in BUILTIN_SETS), [])

    if cur is None:                            # unsorted song
        if n and topn / n >= 0.6:
            return top, "your library"
        if builtin:
            return builtin[0], "known artist"
        tag = map_genre_name(row["tag_genre"])
        if tag and tag.lower() != "pop":
            return tag, "file tag"
        return None, ""

    # already in a genre folder: only move it when we're fairly sure
    if n >= 2 and topn / n >= 0.7 and not same_genre(top, cur):
        return top, "library consensus"

    support = sum(c for f, c in counter.items() if same_genre(f, cur))
    cur_canon = map_genre_name(cur)
    if (builtin and cur_canon in GENRE_NAMES and support == 0
            and not any(same_genre(cur, g) for g in builtin)):
        return builtin[0], "known artist"

    if builtin and any(same_genre(cur, g) for g in builtin):
        return cur, "correct (known artist)"
    if support:
        return cur, "correct (your library)"
    return cur, "kept (no data)"


def remove_empty_dirs(root):
    removed = 0
    dirs = sorted(
        (p for p in root.rglob("*") if p.is_dir()),
        key=lambda p: len(p.parts), reverse=True
    )
    for d in dirs:
        rel = d.relative_to(root)
        if len(rel.parts) >= 2 or d.name.lower() in UNSORTED_NAMES:
            try:
                d.rmdir()
                removed += 1
            except OSError:
                pass
    return removed


class OrganiseWindow(tk.Toplevel):
    def __init__(self, root, app):
        super().__init__(root)
        self.app = app
        self.title("Organise Folder")
        self.geometry("1150x800")
        self.minsize(950, 620)

        self.rows = []
        self.work_root = None
        self.msg_queue = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self.closed = False

        self.source = tk.StringVar(value=str(app.output.get()))
        self.include_sub = tk.BooleanVar(value=True)
        self.online = tk.BooleanVar(value=True)
        self.verify_sorted = tk.BooleanVar(value=False)
        self.delete_dups = tk.BooleanVar(value=True)
        self.only_changes = tk.BooleanVar(value=True)
        self.set_genre = tk.StringVar(value="")
        self.mode_text = tk.StringVar(
            value="Pick your whole music folder to fix everything, or one "
                  "pile (like Unsorted) to sort it into your Music destination."
        )
        self.status = tk.StringVar(value="Pick a folder, then click SCAN & PREVIEW.")
        self.summary = tk.StringVar(value="")

        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.poll_queue)

    # ---------------------------- UI ----------------------------

    def build_ui(self):
        main = ttk.Frame(self, padding=14)
        main.pack(fill="both", expand=True)

        ttk.Label(
            main, text="ORGANISE FOLDER", font=("Segoe UI", 18, "bold")
        ).pack(anchor="w")

        src = ttk.LabelFrame(main, text="Folder to fix", padding=8)
        src.pack(fill="x", pady=(6, 4))
        ttk.Entry(src, textvariable=self.source).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(src, text="Browse", command=self.choose_source).pack(
            side="right", padx=(8, 0)
        )

        ttk.Label(
            main, textvariable=self.mode_text, wraplength=1080
        ).pack(anchor="w", pady=(0, 6))

        opts = ttk.Frame(main)
        opts.pack(fill="x")
        ttk.Checkbutton(
            opts, text="Look up unknown songs online (free, slow)",
            variable=self.online
        ).pack(side="left")
        ttk.Checkbutton(
            opts, text="Double-check already-sorted songs online (slower)",
            variable=self.verify_sorted
        ).pack(side="left", padx=15)
        ttk.Checkbutton(
            opts, text="Delete duplicates", variable=self.delete_dups,
            command=self.refresh_all
        ).pack(side="left")
        ttk.Checkbutton(
            opts, text="Show only songs that need changes",
            variable=self.only_changes, command=self.fill_table
        ).pack(side="left", padx=15)

        actions = ttk.Frame(main)
        actions.pack(fill="x", pady=8)

        self.scan_btn = ttk.Button(
            actions, text="SCAN & PREVIEW", command=self.start_scan
        )
        self.scan_btn.pack(side="left")

        self.apply_btn = ttk.Button(
            actions, text="FIX EVERYTHING", command=self.start_apply,
            state="disabled"
        )
        self.apply_btn.pack(side="left", padx=8)

        self.stop_btn = ttk.Button(
            actions, text="STOP", command=self.stop, state="disabled"
        )
        self.stop_btn.pack(side="left")

        ttk.Button(
            actions, text="KEEP SELECTED WHERE THEY ARE",
            command=self.keep_selected
        ).pack(side="right")
        ttk.Button(
            actions, text="SET GENRE FOR SELECTED",
            command=self.set_selected_genre
        ).pack(side="right", padx=6)
        self.genre_box = ttk.Combobox(
            actions, textvariable=self.set_genre, width=20,
            values=GENRES + ["Unsorted"]
        )
        self.genre_box.pack(side="right")

        frame = ttk.LabelFrame(main, text="Songs", padding=6)
        frame.pack(fill="both", expand=True)

        columns = ("file", "now", "genre", "how", "action")
        self.table = ttk.Treeview(
            frame, columns=columns, show="headings", selectmode="extended"
        )
        spec = {
            "file": ("File", 320), "now": ("Now in", 120),
            "genre": ("Should be", 120), "how": ("Because", 150),
            "action": ("What will happen", 300),
        }
        for col, (label, width) in spec.items():
            self.table.heading(col, text=label)
            self.table.column(col, width=width, anchor="w")

        self.table.tag_configure("move", foreground="#1a7f37")
        self.table.tag_configure("dup", foreground="#b42318")
        self.table.tag_configure("unknown", foreground="#b26b00")
        self.table.tag_configure("same", foreground="#888888")

        tsb = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=tsb.set)
        self.table.pack(side="left", fill="both", expand=True)
        tsb.pack(side="right", fill="y")

        self.progress = ttk.Progressbar(main, mode="determinate")
        self.progress.pack(fill="x", pady=(8, 3))
        ttk.Label(
            main, textvariable=self.status, font=("Segoe UI", 10, "bold")
        ).pack(anchor="w")
        ttk.Label(main, textvariable=self.summary, wraplength=1080).pack(anchor="w")

    def choose_source(self):
        folder = filedialog.askdirectory(initialdir=self.source.get() or None)
        if folder:
            self.source.set(folder)

    # --------------------- row display helpers ---------------------

    def action_text(self, row):
        kind = row_kind_of(row)
        if kind == "dup":
            return "DUPLICATE: will be deleted" if self.delete_dups.get() \
                else "DUPLICATE: left alone"
        if kind == "unknown":
            return "Unknown genre: stays where it is"
        if kind == "same":
            return "Already in the right folder"
        if row["current"]:
            return f"Move {row['current']}  ->  {safe_folder(row['genre'])}"
        return f"Move to {safe_folder(row['genre'])}"

    def row_values(self, row):
        return (
            Path(row["path"]).name, row["current"] or "(unsorted)",
            row["genre"] or "", row["how"], self.action_text(row)
        )

    def shown(self, row):
        return not (self.only_changes.get() and row_kind_of(row) == "same")

    def fill_table(self):
        self.table.delete(*self.table.get_children())
        for i, row in enumerate(self.rows):
            if self.shown(row):
                self.table.insert(
                    "", "end", iid=str(i), values=self.row_values(row),
                    tags=(row_kind_of(row),)
                )
        self.update_summary()

    def refresh_row(self, i):
        iid = str(i)
        row = self.rows[i]
        if self.table.exists(iid):
            self.table.item(
                iid, values=self.row_values(row), tags=(row_kind_of(row),)
            )
        elif self.shown(row):
            self.fill_table()

    def refresh_all(self):
        for i in range(len(self.rows)):
            iid = str(i)
            if self.table.exists(iid):
                self.table.item(
                    iid, values=self.row_values(self.rows[i]),
                    tags=(row_kind_of(self.rows[i]),)
                )
        self.update_summary()

    def existing_folder_keys(self):
        keys = set()
        root = self.work_root
        if root and Path(root).exists():
            for d in Path(root).iterdir():
                if d.is_dir() and not d.name.startswith("_"):
                    keys.add(genre_key(d.name))
        return keys

    def update_summary(self):
        counts = Counter(row_kind_of(r) for r in self.rows)
        existing = self.existing_folder_keys()
        new = sorted({
            safe_folder(r["genre"]) for r in self.rows
            if row_kind_of(r) == "move" and genre_key(r["genre"]) not in existing
        })
        text = (
            f"To move: {counts['move']}   Already correct: {counts['same']}   "
            f"Unknown: {counts['unknown']}   Duplicates: {counts['dup']}"
        )
        if new:
            text += "   |   New folders: " + ", ".join(new)
        self.summary.set(text)

    def set_selected_genre(self):
        genre = canonical_genre(self.set_genre.get(), "")
        selected = self.table.selection()
        if not genre or not selected:
            messagebox.showinfo(
                "Set genre",
                "Select songs in the table and type/choose a genre first.",
                parent=self
            )
            return
        for iid in selected:
            row = self.rows[int(iid)]
            row["genre"], row["how"] = genre, "set by you"
            self.refresh_row(int(iid))
        self.update_summary()

    def keep_selected(self):
        for iid in self.table.selection():
            row = self.rows[int(iid)]
            if row["current"]:
                row["genre"], row["how"] = row["current"], "kept by you"
                row["dup"] = row["dup"]  # duplicates stay duplicates
                self.refresh_row(int(iid))
        self.update_summary()

    # --------------------------- control ---------------------------

    def set_busy(self, busy):
        self.busy = busy
        self.scan_btn.state(["disabled"] if busy else ["!disabled"])
        self.stop_btn.state(["!disabled"] if busy else ["disabled"])
        if busy:
            self.apply_btn.state(["disabled"])

    def stop(self):
        if self.busy:
            self.cancel.set()
            self.status.set("Stopping...")

    def on_close(self):
        if self.busy:
            if not messagebox.askyesno(
                "Still working", "Stop and close this window?", parent=self
            ):
                return
            self.cancel.set()
        self.closed = True
        self.app.organise_win = None
        self.destroy()

    def post(self, *msg):
        self.msg_queue.put(msg)

    # ----------------------------- scan -----------------------------

    def start_scan(self):
        if self.busy:
            return
        source = Path(self.source.get())
        if not source.is_dir():
            messagebox.showerror("Folder not found", "Pick a valid folder.",
                                 parent=self)
            return

        self.cancel.clear()
        self.set_busy(True)
        self.rows = []
        self.table.delete(*self.table.get_children())
        self.progress.configure(value=0, maximum=100)
        self.status.set("Scanning...")

        threading.Thread(
            target=self.scan_thread,
            args=(source, Path(self.app.output.get()), self.include_sub.get(),
                  self.online.get(), self.verify_sorted.get()),
            daemon=True
        ).start()

    def learn_artist_genres(self, root, source):
        """(folder mode) artist key -> Counter(genre) from sorted songs."""
        learned = defaultdict(Counter)
        if not root.exists():
            return learned
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in AUDIO_EXTS:
                continue
            try:
                p.relative_to(source)
                continue
            except ValueError:
                pass
            rel = p.relative_to(root)
            if len(rel.parts) < 2:
                continue
            folder = rel.parts[0]
            if folder.startswith("_") or folder.lower() in UNSORTED_NAMES:
                continue
            artist, _ = parse_filename(p)
            keys = artist_keys(artist)
            if keys:
                learned[keys[0]][folder] += 1
        return learned

    def scan_thread(self, source, dest_root, include_sub, online, verify_sorted):
        try:
            mode = detect_mode(source, dest_root)
            root = source if mode == "library" else dest_root
            self.post("mode", mode, str(root))

            recurse = include_sub or mode == "library"
            pattern = source.rglob("*") if recurse else source.glob("*")
            files = []
            for p in pattern:
                if not p.is_file() or p.suffix.lower() not in AUDIO_EXTS:
                    continue
                try:
                    rel = p.relative_to(source)
                except ValueError:
                    continue
                if any(part.startswith("_") for part in rel.parts[:-1]):
                    continue
                files.append(p)

            total = len(files)
            if not total:
                self.post("scan_done", "No audio files found in that folder.")
                return

            rows = []
            for n, p in enumerate(files, 1):
                if self.cancel.is_set():
                    self.post("scan_done", "Scan stopped.")
                    return
                tags = read_tags(p)
                fn_artist, fn_title = parse_filename(p)
                artist = tags.get("artist") or fn_artist
                title = tags.get("title") or fn_title
                try:
                    size = p.stat().st_size
                except OSError:
                    size = 0
                rows.append({
                    "path": p, "artist": artist, "title": title,
                    "tag_genre": tags.get("genre", ""), "size": size,
                    "current": current_folder(p, root, mode),
                    "genre": None, "how": "", "dup": "",
                    "messy": bool(re.search(
                        r"official|video|lyrics?|audio|_", p.stem, re.I
                    )),
                })
                if n % 25 == 0:
                    self.post("progress", n, total, f"Reading files {n}/{total}")

            # best copy first, so it's the one kept
            rows.sort(
                key=lambda r: (not r["messy"], bool(r["artist"]), r["size"]),
                reverse=True
            )

            self.post("progress", 0, 1, "Checking for duplicates...")
            library = Library(root)
            if mode == "folder":
                library.load(exclude=source, exts=AUDIO_EXTS)
            for row in rows:
                w = make_wanted(row["artist"], row["title"])
                try:
                    label = Path(row["path"]).relative_to(root).as_posix()
                except ValueError:
                    label = Path(row["path"]).name
                _, reason = library.claim_name(w, label=label)
                if reason:
                    row["dup"] = reason

            self.post("progress", 0, 1, "Working out genres...")
            if mode == "library":
                learned = defaultdict(Counter)
                for row in rows:
                    if row["current"] and not row["dup"]:
                        keys = artist_keys(row["artist"])
                        if keys:
                            learned[keys[0]][row["current"]] += 1
            else:
                learned = self.learn_artist_genres(root, source)

            for row in rows:
                if not row["dup"]:
                    row["genre"], row["how"] = decide_genre(row, learned)

            rows.sort(key=lambda r: (str(r["current"] or ""), r["path"].name.lower()))
            self.post("rows", rows)

            if online:
                self.online_lookup(rows, root, verify_sorted)

            self.post("scan_done",
                      "Scan finished. Check the table, fix any genres, then "
                      "click FIX EVERYTHING.")
        except Exception as error:
            self.post("scan_done", f"Scan failed: {error}")

    def online_lookup(self, rows, root, verify_sorted):
        existing = {}
        if Path(root).exists():
            for d in Path(root).iterdir():
                if d.is_dir() and not d.name.startswith("_"):
                    existing.setdefault(genre_key(d.name), d.name)

        pending = []
        for i, r in enumerate(rows):
            if r["dup"]:
                continue
            if r["current"] is None and not r["genre"]:
                pending.append((i, r))
            elif verify_sorted and r["how"] == "kept (no data)":
                pending.append((i, r))

        cache = {}
        done = 0
        for i, row in pending:
            if self.cancel.is_set():
                return
            keys = artist_keys(row["artist"])
            ckey = keys[0] if keys else row["title"].lower()

            if ckey in cache:
                genre, how = cache[ckey], "same artist (online)"
            else:
                try:
                    found = itunes_genre(row["artist"], row["title"])
                except Exception as error:
                    self.post("note", f"Online lookup stopped: {error}")
                    return
                genre = map_genre_name(found)
                if genre and genre.lower() == "pop" and not row["artist"]:
                    genre = None
                cache[ckey], how = genre, "online lookup"
                time.sleep(3.0)  # stay under Apple's rate limit

            if genre:
                if row["current"] is None:
                    row["genre"], row["how"] = genre, how
                    self.post("row", i)
                else:
                    # sorted song: only move into a folder you already have
                    target = existing.get(genre_key(genre))
                    if target and not same_genre(target, row["current"]):
                        row["genre"], row["how"] = target, how
                        self.post("row", i)

            done += 1
            self.post("progress", done, len(pending),
                      f"Looking up online {done}/{len(pending)}")

    # ----------------------------- apply -----------------------------

    def start_apply(self):
        if self.busy or not self.rows or not self.work_root:
            return

        root = Path(self.work_root)
        kinds = Counter(row_kind_of(r) for r in self.rows)
        delete = self.delete_dups.get()
        existing = self.existing_folder_keys()
        new = sorted({
            safe_folder(r["genre"]) for r in self.rows
            if row_kind_of(r) == "move"
            and genre_key(r["genre"]) not in existing
        })

        text = f"Move {kinds['move']} songs to the right genre folders"
        if new:
            text += f" (creating: {', '.join(new)})"
        if kinds["dup"]:
            text += (f"\n\nDELETE {kinds['dup']} duplicate songs permanently "
                     "(the best copy of each is kept)."
                     if delete else
                     f"\n\n{kinds['dup']} duplicates will be left alone.")
        if kinds["unknown"]:
            text += f"\n\n{kinds['unknown']} unknown songs stay where they are."
        text += "\n\nEmpty leftover folders will be removed. Continue?"

        if not messagebox.askyesno("Fix everything?", text, parent=self):
            return

        self.cancel.clear()
        self.set_busy(True)
        self.progress.configure(value=0, maximum=len(self.rows))
        threading.Thread(
            target=self.apply_thread,
            args=(list(self.rows), root, delete),
            daemon=True
        ).start()

    def apply_thread(self, rows, root, delete):
        moved = deleted = skipped = failed = 0
        log = []
        folders = {}
        if root.exists():
            for d in root.iterdir():
                if d.is_dir() and not d.name.startswith("_"):
                    folders.setdefault(genre_key(d.name), d.name)

        def folder_for(genre):
            key = genre_key(genre)
            if key not in folders:
                folders[key] = safe_folder(genre)
            return root / folders[key]

        for n, row in enumerate(rows, 1):
            if self.cancel.is_set():
                break
            path = Path(row["path"])
            kind = row_kind_of(row)
            try:
                if not path.exists():
                    skipped += 1
                elif kind == "dup":
                    if delete:
                        path.unlink()
                        deleted += 1
                        log.append(f"deleted duplicate: {path}  ({row['dup']})")
                    else:
                        skipped += 1
                elif kind == "move":
                    folder = folder_for(row["genre"])
                    folder.mkdir(parents=True, exist_ok=True)
                    dest = folder / path.name
                    if dest.exists():
                        if dest.stat().st_size == path.stat().st_size:
                            if delete:
                                path.unlink()
                                deleted += 1
                                log.append(f"deleted (same file already in {folder.name}): {path}")
                            else:
                                skipped += 1
                            continue
                        k = 2
                        while dest.exists():
                            dest = folder / f"{path.stem} ({k}){path.suffix}"
                            k += 1
                    shutil.move(str(path), str(dest))
                    moved += 1
                    src_name = row["current"] or "(unsorted)"
                    log.append(f"moved: {path.name}  {src_name} -> {folder.name}")
                else:
                    skipped += 1
            except Exception as error:
                failed += 1
                log.append(f"FAILED {path}: {error}")
            finally:
                if n % 5 == 0 or n == len(rows):
                    self.post("progress", n, len(rows), f"Fixing {n}/{len(rows)}")

        cleaned = remove_empty_dirs(root) if root.exists() else 0

        try:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            (root / f"arrange_log_{stamp}.txt").write_text(
                "\n".join(log), encoding="utf-8"
            )
        except Exception:
            pass

        self.post(
            "apply_done",
            f"Moved {moved}, deleted {deleted} duplicates, left {skipped} "
            f"alone, failed {failed}. Removed {cleaned} empty folders."
        )

    # --------------------------- UI polling ---------------------------

    def poll_queue(self):
        try:
            while True:
                msg = self.msg_queue.get_nowait()
                kind = msg[0]

                if kind == "mode":
                    self.work_root = msg[2]
                    if msg[1] == "library":
                        self.mode_text.set(
                            f"Mode: WHOLE LIBRARY. Checking every genre folder "
                            f"inside {msg[2]} and fixing misplaced songs."
                        )
                    else:
                        self.mode_text.set(
                            f"Mode: SORT ONE FOLDER. Songs go into genre folders "
                            f"inside {msg[2]}."
                        )

                elif kind == "progress":
                    _, value, total, text = msg
                    self.progress.configure(maximum=max(1, total), value=value)
                    self.status.set(text)

                elif kind == "rows":
                    self.rows = msg[1]
                    self.fill_table()

                elif kind == "row":
                    self.refresh_row(msg[1])
                    self.update_summary()

                elif kind == "note":
                    self.summary.set(msg[1])

                elif kind == "scan_done":
                    self.set_busy(False)
                    self.status.set(msg[1])
                    self.fill_table()
                    if self.rows:
                        self.apply_btn.state(["!disabled"])

                elif kind == "apply_done":
                    self.set_busy(False)
                    self.status.set(msg[1])
                    self.rows = []
                    self.table.delete(*self.table.get_children())
                    self.summary.set("")
                    messagebox.showinfo("Done", msg[1], parent=self)
        except queue.Empty:
            pass

        if not self.closed:
            self.after(100, self.poll_queue)


if __name__ == "__main__":
    root = tk.Tk()
    app = PartyCollector(root)
    root.mainloop()