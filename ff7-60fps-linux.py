#!/usr/bin/env python3
"""FF7 (2026 edition) + FFNx + 60 FPS on Linux, with PlayStation-style battles.

Fields, menus and the world map run at 60 FPS. Battle models keep the original
15 FPS poses ("stop-motion" look) while the camera and menus stay at 60 FPS.
No 7th Heaven and no extra Wine prefix needed.

Usage:
  python3 ff7-60fps-linux.py install "15 FPS Battle Animations.iro"
  python3 ff7-60fps-linux.py install --smooth-battles
  python3 ff7-60fps-linux.py uninstall

Download the .iro yourself (its author does not allow re-uploads):
  https://www.nexusmods.com/finalfantasy7/mods/138

Options for "install":
  --smooth-battles   fluid 60 FPS battle animations instead of the 15 FPS look
  --no-fix-fields    leave out the fixes for six field maps that misbehave at
                     60 FPS (they are in English, and are skipped automatically
                     if FFNx.toml is already set to another language)
  --stock-settings   keep FFNx's own defaults instead of the PlayStation-style
                     ones listed in SETTINGS below (60 FPS is always set)
  --reset-settings   when reinstalling, start over with a fresh FFNx.toml
                     (by default your current one is kept)
  --game DIR         game folder, if it is not found automatically
  --ffnx-zip FILE    use an FFNx-Steam-*.zip you already downloaded
  --mod-zip FILE     use a source zip of ff7-60fps-mod you already downloaded

Credits:
  FFNx                       https://github.com/julianxhokaxhiu/FFNx
  60/30 FPS Gameplay         https://github.com/tangtang95/ff7-60fps-mod
  15 FPS Battle Animations   Reaccount, on Nexus Mods

This script contains none of their files. Python 3.9+, standard library only.
"""
import argparse
import json
import lzma
import operator
import re
import shlex
import shutil
import struct
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath

APP_ID = "3837340"
FFNX_API = "https://api.github.com/repos/julianxhokaxhiu/FFNx/releases/latest"
# 60/30 FPS Gameplay v1.16, pinned so that results do not change on their own.
MOD_COMMIT = "75b7612d9dcebfd94a843c257be3b478d883d28b"
MOD_URL = f"https://codeload.github.com/tangtang95/ff7-60fps-mod/zip/{MOD_COMMIT}"
MOD_ID = "c0d1e191-a251-465d-8a3c-a3be5366d849"

MANIFEST = ".ff7-60fps-installed.json"
BACKUP = ".ff7-60fps-backup"
LAUNCHER = "play-60fps.sh"
# Manifest written by the first (Portuguese) version of this script.
OLD_MANIFEST = ".ff7-60fps-instalado.json"
# Written to FFNx.toml on a fresh install. Edit this list to taste.
SETTINGS = {
    "borderless": "true",                # borderless fullscreen
    "ff7_psx_mode": "true",              # 320x240 rendering, PlayStation look
    "enable_ntscj_gamut_mode": "true",   # colors of 1990s Japanese TV sets
    "enable_analogue_controls": "true",  # analog movement and battle camera
    "enable_auto_run": "true",           # walk or run depending on stick tilt
    "enable_steam_achievements": "true",
}
# Always set: the animation files need the 60 FPS mode.
REQUIRED_SETTINGS = {"ff7_fps_limiter": "3"}

# Lowest priority first.
MOD_FOLDERS = ["FieldAnimation", "BattleAnimation", "KOTRAnimation60FPS"]


class UserError(Exception):
    """A problem the user can understand and act on."""


# ------------------------------------------------------------------ helpers

def find(base, *parts):
    """Resolve a path ignoring case; None if it does not exist."""
    current = Path(base)
    for part in parts:
        if not current.is_dir():
            return None
        exact = current / part
        if exact.exists():
            current = exact
            continue
        current = next((p for p in current.iterdir() if p.name.lower() == part.lower()), None)
        if current is None:
            return None
    return current


def target_path(base, rel):
    """Path inside base, reusing existing names that only differ in case."""
    current = Path(base)
    for part in PurePosixPath(rel).parts:
        if part in ("..", "/", ""):
            raise UserError(f"Suspicious path inside the package: {rel}")
        current = find(current, part) or current / part
    return current


def download(url, dest):
    print(f"  downloading {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "ff7-60fps-linux"})
    try:
        with urllib.request.urlopen(request, timeout=60) as r, open(dest, "wb") as f:
            shutil.copyfileobj(r, f)
    except OSError as e:
        raise UserError(f"Could not download {url}\n  Reason: {e}") from e
    return dest


# ----------------------------------------------------------- locate the game

def check_game(folder):
    folder = Path(folder).expanduser().resolve()
    workdir = find(folder, "ff7", "workingdir")
    exe = find(folder, "ff7", "resources", "ff7_1.02", "ff7_en")
    if workdir and exe:
        return folder, workdir, exe
    return None


def locate_game(given):
    if given:
        found = check_game(given)
        if not found:
            raise UserError(f"{given} does not look like the 2026 edition of FF7 "
                            "(ff7/workingdir or ff7/resources/ff7_1.02/ff7_en is missing).")
        return found

    home = Path.home()
    roots = [home / ".steam/root", home / ".steam/steam", home / ".local/share/Steam",
             home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
             home / "snap/steam/common/.local/share/Steam"]
    libraries = []
    for root in roots:
        vdf = root / "steamapps/libraryfolders.vdf"
        if vdf.is_file():
            libraries.append(root)
            text = vdf.read_text(encoding="utf-8", errors="replace")
            libraries += [Path(p) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    for library in libraries:
        manifest = library / f"steamapps/appmanifest_{APP_ID}.acf"
        if manifest.is_file():
            text = manifest.read_text(encoding="utf-8", errors="replace")
            m = re.search(r'"installdir"\s+"([^"]+)"', text)
            found = m and check_game(library / "steamapps/common" / m.group(1))
            if found:
                return found
    raise UserError("FF7 (2026) was not found in your Steam libraries.\n"
                    '  Point to it with: --game "/path/to/the/game/folder"')


# --------------------------------------------------------------- .iro reader

def unpack_lzs(data):
    """Decompress FF7-style LZS (4 KB window)."""
    out, window, pos, i = bytearray(), bytearray(4096), 0xFEE, 0
    while i < len(data):
        control = data[i]
        i += 1
        for bit in range(8):
            if i >= len(data):
                break
            if control >> bit & 1:
                b = data[i]
                i += 1
                out.append(b)
                window[pos] = b
                pos = (pos + 1) & 0xFFF
            else:
                if i + 1 >= len(data):
                    return bytes(out)
                low, high = data[i], data[i + 1]
                i += 2
                start = low | (high & 0xF0) << 4
                for k in range((high & 0x0F) + 3):
                    b = window[(start + k) & 0xFFF]
                    out.append(b)
                    window[pos] = b
                    pos = (pos + 1) & 0xFFF
    return bytes(out)


def unpack_lzma(data, name):
    size, props_size = struct.unpack("<ii", data[:8])
    props, body = data[8:8 + props_size], data[8 + props_size:]
    lclppb, dict_size = props[0], struct.unpack("<I", props[1:5])[0]
    lzma_filter = {"id": lzma.FILTER_LZMA1, "dict_size": max(dict_size, 4096),
                   "lc": lclppb % 9, "lp": lclppb // 9 % 5, "pb": lclppb // 45}
    result = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[lzma_filter]).decompress(body, size)
    if len(result) != size:
        raise UserError(f"Damaged file inside the .iro: {name}")
    return result


def read_iro(path):
    """Return {path: content} for a 7th Heaven .iro archive."""
    files = {}
    with open(path, "rb") as f:
        header = f.read(16)
        if len(header) < 16 or header[:4] != b"IROS":
            raise UserError(f"{path} is not a valid .iro file.")
        version, flags, directory = struct.unpack("<iii", header[4:])
        if not 0x10000 <= version <= 0x10002:
            raise UserError(f"Unknown .iro version: {version:#x}")
        if flags & 1:
            raise UserError("This .iro is an update patch. Download the full mod instead.")
        f.seek(directory)
        count = struct.unpack("<i", f.read(4))[0]
        if count == -1:  # the directory is stored further ahead
            f.seek(struct.unpack("<q", f.read(8))[0])
            count = struct.unpack("<i", f.read(4))[0]
        entries = []
        for _ in range(count):
            start = f.tell()
            size, name_size = struct.unpack("<HH", f.read(4))
            name = f.read(name_size).decode("utf-16-le").replace("\\", "/")
            flags = struct.unpack("<i", f.read(4))[0]
            if version < 0x10001:
                offset = struct.unpack("<i", f.read(4))[0]
            else:
                offset = struct.unpack("<q", f.read(8))[0]
            length = struct.unpack("<i", f.read(4))[0]
            entries.append((name, flags & 0xF, offset, length))
            f.seek(start + size)
        for name, compression, offset, length in entries:
            f.seek(offset)
            data = f.read(length)
            if compression == 1:
                data = unpack_lzs(data)
            elif compression == 2:
                data = unpack_lzma(data, name)
            elif compression:
                raise UserError(f"Unknown compression in {name}")
            files[name] = data
    return files


# ------------------------------------------- mod.xml: which folders are active

OPERATORS = {"=": operator.eq, "!=": operator.ne, "<": operator.lt,
             ">": operator.gt, "<=": operator.le, ">=": operator.ge}


def compare(expression, values):
    m = re.fullmatch(r"\s*(\S+?)\s*(!=|<=|>=|=|<|>)\s*(-?\d+)\s*", expression or "")
    if not m:
        raise UserError(f"Unknown condition in mod.xml: {expression}")
    name = m.group(1).lower()
    return name in values and OPERATORS[m.group(2)](values[name], int(m.group(3)))


def active_folders(mod_xml, fix_fields):
    """Folders 7th Heaven would enable with default options, highest priority first."""
    root = ET.fromstring(mod_xml.lstrip(b"\xef\xbb\xbf"))
    own = {"ffnx_ff7_fps_limiter": 3}
    for option in root.iter("ConfigOption"):
        own[option.findtext("ID", "").strip().lower()] = int(option.findtext("Default", "0"))
    # What 7th Heaven would report for 60/30 FPS Gameplay, which we install too.
    gameplay = {"fpsmode": 3, "advancedfa": 0, "flevelfix": int(fix_fields)}

    def check(node):
        children = list(node)
        if node.tag == "And":
            return all(map(check, children))
        if node.tag == "Or":
            return any(map(check, children))
        if node.tag == "Not":
            return not any(map(check, children))
        text = (node.text or "").strip()
        if node.tag == "Mod":
            return text.lower() == MOD_ID
        if node.tag == "GameLanguage":
            return text.upper() in ("EN", "ANY", "*")
        if node.tag == "Option":
            other = node.get("Mod")
            if other:
                return other.strip().lower() == MOD_ID and compare(text, gameplay)
            return compare(text, own)
        raise UserError(f"Unknown condition in mod.xml: <{node.tag}>")

    if root.find("Conditional") is not None:
        print("  note: this .iro has folders that change during play; "
              "FFNx alone cannot switch them, so they are skipped")
    folders = root.findall("ModFolder")
    if not folders and root.find("Conditional") is None:
        return [""]
    active = []
    for folder in folders:
        when = folder.find("ActiveWhen")
        if when is not None:
            enabled = all(map(check, list(when)))
        elif folder.get("ActiveWhen"):
            enabled = compare(folder.get("ActiveWhen"), own)
        else:
            enabled = True
        if enabled:
            active.append(folder.get("Folder", "").replace("\\", "/").strip("/") + "/")
    return active


# -------------------------------------------------------- reversible install

class Installation:
    """Writes files and records them, so "uninstall" restores the original state."""

    def __init__(self, workdir):
        self.workdir = workdir
        self.created, self.replaced = [], []
        self._seen = set()

    def save_manifest(self):
        (self.workdir / MANIFEST).write_text(
            json.dumps({"created": self.created, "replaced": self.replaced}, indent=1),
            encoding="utf-8")

    def write(self, rel, data):
        target = target_path(self.workdir, rel)
        key = target.relative_to(self.workdir).as_posix()
        if key not in self._seen:
            self._seen.add(key)
            if target.exists():
                copy = self.workdir / BACKUP / key
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, copy)
                self.replaced.append(key)
            else:
                self.created.append(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target


def current_manifest(workdir):
    return next((workdir / n for n in (MANIFEST, OLD_MANIFEST) if (workdir / n).is_file()), None)


def uninstall(workdir):
    manifest = current_manifest(workdir)
    if not manifest:
        return False
    info = json.loads(manifest.read_text(encoding="utf-8"))
    folders = set()
    for rel in info.get("created", info.get("criados", [])):
        target = workdir / rel
        target.unlink(missing_ok=True)
        folders.update(p for p in target.parents if workdir in p.parents)
    for rel in info.get("replaced", info.get("trocados", [])):
        copy = workdir / BACKUP / rel
        if copy.is_file():
            shutil.copy2(copy, workdir / rel)
    for folder in sorted(folders, key=lambda p: len(p.parts), reverse=True):
        try:
            folder.rmdir()  # only succeeds when empty
        except OSError:
            pass
    shutil.rmtree(workdir / BACKUP, ignore_errors=True)
    manifest.unlink()
    return True


# ------------------------------------------------------------------- install

def get_ffnx(tmp):
    release = json.loads(download(FFNX_API, tmp / "ffnx.json").read_text(encoding="utf-8"))
    for asset in release.get("assets", []):
        if asset["name"].startswith("FFNx-Steam") and asset["name"].endswith(".zip"):
            print(f"  FFNx {release.get('tag_name', '')}")
            return download(asset["browser_download_url"], tmp / "ffnx.zip")
    raise UserError("The FFNx-Steam package is missing from the latest FFNx release.")


def change_settings(text, settings):
    for name, value in settings.items():
        text, count = re.subn(rf"(?m)^([ \t]*{name}[ \t]*=[ \t]*)[^\s#]+",
                              rf"\g<1>{value}", text)
        if not count and name in REQUIRED_SETTINGS:
            raise UserError(f"Could not find {name} in FFNx.toml.")
        if not count:
            print(f"  note: this FFNx version has no {name} setting; skipped")
    return text


def plays_in_english(config):
    """0 = automatic, which means English for ff7_en.exe; 1 = English."""
    m = re.search(rb"(?m)^\s*game_language\s*=\s*(\d+)", config or b"")
    return not m or int(m.group(1)) in (0, 1)


def copy_60fps_mod(inst, mod_zip, extras):
    total = 0
    with zipfile.ZipFile(mod_zip) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        for folder in MOD_FOLDERS + extras:
            # .../src/<folder>/<char|battle|magic|flevel>/<file>
            selected = [n for n in names if f"/src/{folder}/" in n]
            if not selected:
                raise UserError(f"Folder {folder} is missing from the mod zip.")
            for n in selected:
                inst.write("direct/" + n.split(f"/src/{folder}/", 1)[1], z.read(n))
            total += len(selected)
    return total


def select_15fps(files, fix_fields):
    """Pick the battle files of the 15 FPS mod as {path under direct/: content}."""
    mod_xml = next((d for n, d in files.items() if n.lower() == "mod.xml"), None)
    roots = active_folders(mod_xml, fix_fields) if mod_xml else [""]
    chosen = {}
    for root in roots:  # first match wins, as in 7th Heaven
        for name, data in files.items():
            if not name.lower().startswith(root.lower()):
                continue
            parts = name[len(root):].split("/")
            if parts[0].lower() == "direct":
                parts = parts[1:]
            archive = parts[0].lower().removesuffix(".lgp")
            if len(parts) > 1 and archive in ("battle", "magic"):
                rel = "/".join(["direct", archive, *parts[1:]])
                chosen.setdefault(rel.lower(), (rel, data))
    if not chosen:
        raise UserError("No battle animations (battle/ or magic/) found in this .iro.\n"
                        "  Is it the 15 FPS Battle Animations mod?")
    return chosen.values()


LAUNCHER_SH = """#!/usr/bin/env bash
# Starts classic FF7 with FFNx instead of the 2026 executable.
# Steam launch option:  "<this file>" %command%
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "$#" -eq 0 ]; then
    echo "Use this file in the Steam launch options, followed by %command%." >&2
    exit 1
fi
args=()
replaced=0
for a in "$@"; do
    case "$a" in
        *.[eE][xX][eE]) args+=("$dir/ff7_en.exe"); replaced=1 ;;
        *) args+=("$a") ;;
    esac
done
if [ "$replaced" -eq 0 ]; then
    echo "No game executable found in the Steam command." >&2
    exit 1
fi
cd "$dir" || exit 1
exec "${args[@]}"
"""


def install(args):
    if bool(args.iro) == args.smooth_battles:
        raise UserError("Give the 15 FPS Battle Animations .iro file, or use --smooth-battles.\n"
                        "  Download: https://www.nexusmods.com/finalfantasy7/mods/138")
    game, workdir, exe = locate_game(args.game)
    print(f"Game: {game}")
    for path in (args.iro, args.ffnx_zip, args.mod_zip):
        if path and not Path(path).is_file():
            raise UserError(f"File not found: {path}")

    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        old_config = None
        if current_manifest(workdir):
            toml = find(workdir, "FFNx.toml")
            if toml and not args.reset_settings:
                old_config = toml.read_bytes()
        fix_fields = args.fix_fields and plays_in_english(old_config)
        if args.fix_fields and not fix_fields:
            print("  note: field fixes skipped, because they only exist in English")

        # Read and download everything before touching the game.
        battle_files = select_15fps(read_iro(args.iro), fix_fields) if args.iro else []
        print("1/4 FFNx")
        ffnx = Path(args.ffnx_zip) if args.ffnx_zip else get_ffnx(tmp)
        print("2/4 60/30 FPS Gameplay mod (about 100 MB unpacked)")
        mod = Path(args.mod_zip) if args.mod_zip else download(MOD_URL, tmp / "mod.zip")
        for z in (ffnx, mod):
            if not zipfile.is_zipfile(z):
                raise UserError(f"{z} is not a valid zip file (incomplete download?).")

        if current_manifest(workdir):
            uninstall(workdir)
            print("  previous installation removed")

        inst = Installation(workdir)
        try:
            print("3/4 Preparing the game")
            with zipfile.ZipFile(ffnx) as z:
                names = [n for n in z.namelist() if not n.endswith("/")]
                if not any(n.lower() == "af3dn.p" for n in names):
                    raise UserError("That zip is not the FFNx-Steam package (AF3DN.P is missing).")
                for n in names:
                    data = z.read(n)
                    if n.lower() == "ffnx.toml":
                        settings = dict(REQUIRED_SETTINGS)
                        if old_config:
                            print("  keeping your current FFNx.toml")
                        elif not args.stock_settings:
                            settings.update(SETTINGS)
                        text = (old_config or data).decode("utf-8")
                        data = change_settings(text, settings).encode("utf-8")
                    inst.write(n, data)
            inst.write("ff7_en.exe", exe.read_bytes())
            inst.write("steam_appid.txt", APP_ID.encode())
            if not find(workdir, "data", "kernel", "window.bin"):
                window = find(workdir, "data", "lang-ja", "kernel", "window.bin")
                if not window:
                    raise UserError("data/lang-ja/kernel/window.bin is missing. Verify the game "
                                    "files in Steam and try again.")
                inst.write("data/kernel/window.bin", window.read_bytes())

            print("4/4 Animations")
            extras = ["Flevel60FPSFix"] if fix_fields else []
            print(f"  {copy_60fps_mod(inst, mod, extras)} files from 60/30 FPS Gameplay")
            for rel, data in battle_files:
                inst.write(rel, data)
            if battle_files:
                print(f"  {len(battle_files)} files from 15 FPS Battle Animations")
            launcher = inst.write(LAUNCHER, LAUNCHER_SH.encode("utf-8"))
            launcher.chmod(0o755)
            inst.save_manifest()
        except BaseException:
            print("Something went wrong; restoring the previous state...", file=sys.stderr)
            inst.save_manifest()
            uninstall(workdir)
            raise

    print("\nDone. One step left, in Steam:")
    print("  Right-click the game > Properties > General > Launch Options, and paste:\n")
    print(f"  {shlex.quote(str(launcher))} %command%\n")
    print(f"If the game does not start, check:\n  {workdir / 'FFNx.log'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    i = sub.add_parser("install", help="install FFNx and the 60 FPS files")
    i.add_argument("iro", nargs="?", help="15 FPS Battle Animations .iro file")
    i.add_argument("--smooth-battles", action="store_true")
    i.add_argument("--fix-fields", action=argparse.BooleanOptionalAction, default=True)
    i.add_argument("--stock-settings", action="store_true")
    i.add_argument("--reset-settings", action="store_true")
    i.add_argument("--game")
    i.add_argument("--ffnx-zip")
    i.add_argument("--mod-zip")
    u = sub.add_parser("uninstall", help="restore the original game files")
    u.add_argument("--game")
    args = parser.parse_args()
    try:
        if args.action == "install":
            install(args)
        elif uninstall(locate_game(args.game)[1]):
            print("Uninstalled. Remember to clear the launch options in Steam.")
        else:
            print("Nothing to uninstall.")
    except UserError as e:
        sys.exit(f"\nERROR: {e}")
    except (OSError, ValueError, zipfile.BadZipFile, lzma.LZMAError,
            struct.error, ET.ParseError) as e:
        sys.exit(f"\nUNEXPECTED ERROR: {e}")


if __name__ == "__main__":
    main()
