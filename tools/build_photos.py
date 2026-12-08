#!/usr/bin/env python3
"""
מכין את התמונות לאתר:
- קורא את התיקייה "תמונות" (קטגוריה / אלבום / קבצים)
- יוצר גרסה לאתר (2000px) ותמונה ממוזערת (720px) עם שמות באנגלית
- מסובב לפי EXIF ומוחק מטא-דאטה (כולל מיקום GPS) מהקבצים שעולים לאינטרנט
- כותב את site/assets/js/data.js

הרצה (מתוך תיקיית המאגר):
    python3 -I tools/build_photos.py                      # התמונות בתיקייה "תמונות" ליד המאגר
    python3 -I tools/build_photos.py "/נתיב/לתיקיית/התמונות"  # או נתיב מפורש
המקור לא משתנה. אפשר להריץ שוב בכל פעם שמוסיפים/מוחקים תמונות.
דורש macOS (משתמש בכלי sips המובנה) ו-Python 3.
"""
import json, os, re, shutil, struct, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

SITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # שורש המאגר = האתר
SRC = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(os.path.dirname(SITE), "תמונות")
OUT = os.path.join(SITE, "photos")
FULL_PX, THUMB_PX = 2000, 720
FULL_Q, THUMB_Q = 76, 70

# סדר הקטגוריות באתר, שם באנגלית לכתובת, ושורת תיאור
CATEGORIES = [
    ("בר מצוות", "bar-mitzvah", "כניסה לעול מצוות, בגובה העיניים"),
    ("הצעות נישואין", "proposals", "הרגע שבו הכל מתחיל"),
    ("חתונה", "weddings", "היום הכי מרגש — בלי לפספס שנייה"),
    ("בריתות", "brit", "ברכה ראשונה ודמעות של שמחה"),
    ("בוקים", "sessions", "סשנים אישיים — אנשים, חיות ומכונות"),
    ("הנחות תפילין", "tefillin", "רגע של קדושה וחיבור"),
    ("אירוסין", "engagements", "שמחה, ריקודים ומשפחה"),
    ("הופעות", "concerts", "האנרגיה של הבמה"),
    ("כנסים ואירועים פרטיים", "events", "אירועים מוסדיים ופרטיים"),
    ("הכנסת ספר תורה", "sefer-torah", "שמחה של קהילה שלמה"),
]
# תמונת הכריכה של כל אלבום (שם הקובץ המקורי). אלבום שלא מופיע כאן – הכריכה היא התמונה הראשונה.
# הכריכה מוצגת ראשונה גם בתוך האלבום.
COVERS = {
    "אירוסין": ["אירוסין משה & מלכה 31.jpg"],
    "בריתות": ["ברית מילה אורי גליסקו 17.jpg", "ברית מילה משפחת אזרף 85.jpg", "התמונות שלכם 67.jpg"],
    "הצעות נישואין": ["הצעת נישואין אוהד ולידור 43.jpg", "YIS04160.jpg", "הצעת נישואין סער ולורן 4.jpg", "הצעת נישואין 34.jpg"],
    "חתונה": ["DSC02390.jpg"],
    "הכנסת ספר תורה": [" הכנסת ס׳׳ת עמק דורון 115.jpg"],
    "הופעות": ["כנס דרך עמ׳׳י 254.jpg"],
    "כנסים ואירועים פרטיים": ["מסיבת סיום ו׳ ממ׳׳ד אתרוג 144.jpg", "כנס דרך עמ׳׳י 154.jpg"],
    "בר מצוות": ["בר מצווה יוסף גשטטנר 114.jpg", "בר מצווה פיטוסי 201.jpg", "בר מצווה ישראל מאיר 320.jpg", "בר מצווה יהודה 260.jpg"],
}
# תיקון שמות שהדרייב שבר (גרש/גרשיים הוחלפו ב-_)
TITLE_FIX = {"ס_ת": "ס״ת", "עמ_י": "עמ״י"}
# תמונות לסליידר הראשי (קטגוריה, אלבום, שם קובץ מקור)
HERO = [
    ("אירוסין", "ברק ולילך", "אירוסין ברק ולילך 177.jpg"),
    ("בוקים", "בוק סוסים", "חוות הרודיון 27.jpg"),
    ("הופעות", "בן צור", "כנס דרך עמ׳׳י 298.jpg"),
    ("בריתות", "אפרים אנקאווה", "ברית מילה אפרים אנקאווה 257.jpg"),
    ("בר מצוות", "יהודה פיטוסי", "בר מצווה פיטוסי 237.jpg"),
]

IMG_RE = re.compile(r"\.(jpe?g)$", re.I)


def natural_key(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def fix_title(name):
    for k, v in TITLE_FIX.items():
        name = name.replace(k, v)
    return name.strip()


def read_orientation(path):
    """מחזיר את תג ה-Orientation מה-EXIF (1 אם אין)."""
    with open(path, "rb") as f:
        data = f.read(256 * 1024)
    if data[:2] != b"\xff\xd8":
        return 1
    i = 2
    while i + 4 < len(data):
        if data[i] != 0xFF:
            return 1
        marker = data[i + 1]
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker == 0xE1 and data[i + 4:i + 10] == b"Exif\x00\x00":
            t = i + 10
            bo = "<" if data[t:t + 2] == b"II" else ">"
            ifd = t + struct.unpack(bo + "I", data[t + 4:t + 8])[0]
            n = struct.unpack(bo + "H", data[ifd:ifd + 2])[0]
            for k in range(n):
                e = ifd + 2 + k * 12
                tag = struct.unpack(bo + "H", data[e:e + 2])[0]
                if tag == 0x0112:
                    return struct.unpack(bo + "H", data[e + 8:e + 10])[0]
            return 1
        if marker == 0xDA:
            return 1
        i += 2 + seg_len
    return 1


def strip_metadata(path):
    """מסיר את מקטעי APP1 (EXIF/XMP – כולל GPS) ו-COM. משאיר פרופיל צבע."""
    with open(path, "rb") as f:
        data = f.read()
    out = bytearray(data[:2])
    i = 2
    while i + 4 <= len(data):
        marker = data[i + 1]
        if marker == 0xDA:  # מכאן והלאה – נתוני התמונה
            out += data[i:]
            break
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        seg = data[i:i + 2 + seg_len]
        if marker not in (0xE1, 0xFE, 0xED):
            out += seg
        i += 2 + seg_len
    with open(path, "wb") as f:
        f.write(out)


def sips(*args):
    subprocess.run(["sips", *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def dims(path):
    r = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", path],
                       capture_output=True, text=True, check=True).stdout
    w = int(re.search(r"pixelWidth: (\d+)", r).group(1))
    h = int(re.search(r"pixelHeight: (\d+)", r).group(1))
    return w, h


def process(job):
    src, full, thumb = job
    rot = {3: "180", 6: "90", 8: "270"}.get(read_orientation(src))
    for dst, px, q in ((full, FULL_PX, FULL_Q), (thumb, THUMB_PX, THUMB_Q)):
        args = ["-s", "format", "jpeg", "-s", "formatOptions", str(q)]
        if rot:
            args += ["-r", rot]
        sips(*args, "-Z", str(px), src, "--out", dst)
        strip_metadata(dst)
    w, h = dims(full)
    return w, h


def main():
    if not os.path.isdir(SRC):
        sys.exit("לא נמצאה תיקיית תמונות: " + SRC)
    known = {c[0] for c in CATEGORIES}
    extra = [d for d in sorted(os.listdir(SRC)) if os.path.isdir(os.path.join(SRC, d)) and d not in known]
    cats = CATEGORIES + [(d, f"cat-{i + 1}", "") for i, d in enumerate(extra)]

    jobs, plan = [], []
    hero_keys = {(c, a, f) for c, a, f in HERO}
    for heb, slug, tagline in cats:
        cdir = os.path.join(SRC, heb)
        if not os.path.isdir(cdir):
            continue
        albums = []
        for ai, alb in enumerate(sorted((d for d in os.listdir(cdir) if os.path.isdir(os.path.join(cdir, d))), key=natural_key)):
            files = sorted((f for f in os.listdir(os.path.join(cdir, alb)) if IMG_RE.search(f)), key=natural_key)
            if not files:
                continue
            covers = set(COVERS.get(heb, []))
            files.sort(key=lambda f: f not in covers)  # הכריכה ראשונה, השאר בסדר המקורי
            aslug = f"album-{ai + 1:02d}"
            os.makedirs(os.path.join(OUT, slug, aslug), exist_ok=True)
            photos = []
            for pi, f in enumerate(files):
                base = f"photos/{slug}/{aslug}/{pi + 1:02d}"
                job = (os.path.join(cdir, alb, f), os.path.join(SITE, base + ".jpg"), os.path.join(SITE, base + "-t.jpg"))
                jobs.append(job)
                photos.append({"f": base + ".jpg", "t": base + "-t.jpg", "_job": job,
                               "_hero": (heb, alb, f) in hero_keys})
            albums.append({"slug": aslug, "title": fix_title(alb), "photos": photos})
        plan.append({"slug": slug, "title": heb, "tagline": tagline, "albums": albums})

    shutil.rmtree(OUT, ignore_errors=True)
    for j in jobs:
        os.makedirs(os.path.dirname(j[1]), exist_ok=True)
    print(f"מעבד {len(jobs)} תמונות…")
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
        sizes = dict(zip(jobs, ex.map(process, jobs)))

    hero = []
    for c in plan:
        for a in c["albums"]:
            for p in a["photos"]:
                p["w"], p["h"] = sizes[p.pop("_job")]
                if p.pop("_hero"):
                    hero.append({**p, "cat": c["slug"], "album": a["slug"]})
    data = {"categories": plan, "hero": hero}
    with open(os.path.join(SITE, "assets", "js", "data.js"), "w", encoding="utf-8") as f:
        f.write("/* נוצר אוטומטית ע״י tools/build_photos.py — לא לערוך ידנית */\n")
        f.write("window.PORTFOLIO = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print("✓ נכתב assets/js/data.js —", len(plan), "קטגוריות,", sum(len(c["albums"]) for c in plan), "אלבומים")


if __name__ == "__main__":
    main()
