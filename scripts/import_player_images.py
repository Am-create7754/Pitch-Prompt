"""Import ONE photo per player from a local image archive into the frontend.

    .venv/Scripts/python.exe scripts/import_player_images.py <archive/images dir>

The archive has one folder per player (e.g. `virat_kohli/`) with 10-19 photos each.
For every folder mapped below to a Cricsheet player id, this copies a single image to
`frontend/public/players/<player_id>.jpg` and regenerates
`frontend/src/assets/playerImages.js`. Standard library only (no image dependency).

Identity (CLAUDE.md rule 13): folders are mapped to registry ids EXPLICITLY -- each
id was checked against the player's actual IPL seasons, because name resolution alone
got two wrong (see `EXCLUDED`). Folders for players absent from the IPL dataset are
skipped.
"""

from __future__ import annotations

import shutil
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT_DIR = REPO / "frontend" / "public" / "players"
MAP_FILE = REPO / "frontend" / "src" / "assets" / "playerImages.js"

# folder -> (Cricsheet player_id, display name). Verified against IPL seasons/teams.
PLAYERS: dict[str, tuple[str, str]] = {
    "aaron_finch": ("b8d490fd", "AJ Finch"), "adam_zampa": ("14f96089", "A Zampa"), "adil_rashid": ("249d60c9", "AU Rashid"),
    "alex_carey": ("69d03465", "AT Carey"), "andre_russell": ("bbd41817", "AD Russell"), "angelo_mathews": ("896d78ad", "AD Mathews"),
    "anrich_nortje": ("acdc62f5", "A Nortje"), "ben_stokes": ("e087956b", "BA Stokes"), "bhuvneshwar_kumar": ("2e81a32d", "B Kumar"),
    "chris_morris": ("fb66ce1f", "CH Morris"), "dale_steyn": ("8fd1a8f5", "DW Steyn"), "david_warner": ("dcce6f09", "DA Warner"),
    "dinesh_karthik": ("c03f1114", "KD Karthik"), "eoin_morgan": ("d2a6c0e6", "EJG Morgan"), "faf_du_plessis": ("3355b542", "F du Plessis"),
    "gulbadin_naib": ("9f77963a", "Gulbadin Naib"), "hardik_pandya": ("dbe50b21", "HH Pandya"), "isuru_udana": ("ac5ae4af", "I Udana"),
    "jason_behrendorff": ("4933f499", "JP Behrendorff"), "jason_holder": ("0f721006", "JO Holder"), "jason_roy": ("d1c36f5c", "JJ Roy"),
    "jasprit_bumrah": ("462411b3", "JJ Bumrah"), "jeevan_mendis": ("9868bc75", "BMAJ Mendis"), "joe_root": ("a343262c", "JE Root"),
    "jonny_bairstow": ("abb83e27", "JM Bairstow"), "jos_buttler": ("99b75528", "JC Buttler"), "jp_duminy": ("2e8994e7", "JP Duminy"),
    "k._l._rahul": ("b17e2f24", "KL Rahul"), "kane_williamson": ("d027ba9f", "KS Williamson"), "kemar_roach": ("78eb4223", "KAJ Roach"),
    "kuldeep_yadav": ("8d2c70ad", "Kuldeep Yadav"), "kusal_perera": ("f21043a5", "MDKJ Perera"), "lasith_malinga": ("a12e1d51", "SL Malinga"),
    "lungi_ngidi": ("f834dcfc", "L Ngidi"), "marcus_stoinis": ("d9273ee7", "MP Stoinis"), "mitchell_starc": ("3fb19989", "MA Starc"),
    "moeen_ali": ("bb351c23", "MM Ali"), "mohammad_hafeez": ("9ab63e7b", "Mohammad Hafeez"), "ms_dhoni": ("4a8a2e3b", "MS Dhoni"),
    "mujeeb_ur_rahman": ("7d92277a", "Mujeeb Ur Rahman"), "nathan_coulter-nile": ("56ab442f", "NM Coulter-Nile"),
    "nicholas_pooran": ("3241e3fd", "N Pooran"), "pat_cummins": ("ded9240e", "PJ Cummins"), "quinton_de_kock": ("372455c4", "Q de Kock"),
    "rashid_khan": ("5f547c8b", "Rashid Khan"), "ravindra_jadeja": ("fe93fd9d", "RA Jadeja"), "rohit_sharma": ("740742ef", "RG Sharma"),
    "ross_taylor": ("b61a3e1a", "LRPL Taylor"), "shakib_al_hasan": ("7dc35884", "Shakib Al Hasan"), "shikhar_dhawan": ("0a476045", "S Dhawan"),
    "shimron_hetmyer": ("48a1d7b7", "SO Hetmyer"), "shoaib_malik": ("64c34cd0", "Shoaib Malik"), "steve_smith": ("30a45b23", "SPD Smith"),
    "tabraiz_shamsi": ("a03bba42", "T Shamsi"), "thisara_perera": ("0f12f9df", "NLTC Perera"), "tom_curran": ("e86754b2", "TK Curran"),
    "trent_boult": ("a818c1be", "TA Boult"), "vijay_shankar": ("0994d0ae", "V Shankar"), "virat_kohli": ("ba607b88", "V Kohli"),
}

EXCLUDED = {
    "avishka_fernando": "name resolution matched CRD Fernando (IPL 2008-2010: Dilhara Fernando), a different player",
    "shadab_khan": "name resolution matched SN Khan (IPL 2015-2026: Sarfaraz Khan), a different player",
    "babar_azam": "not in the IPL dataset", "fakhar_zaman": "not in the IPL dataset", "imam-ul-haq": "not in the IPL dataset",
    "mushfiqur_rahim": "not in the IPL dataset", "samiullah_shinwari": "not in the IPL dataset", "sarfaraz_ahmed": "not in the IPL dataset",
}

# folder -> filename, set after visually reviewing the automatic pick (a group photo,
# a different person in frame, a logo, a tiny figure in an action shot, ...): a clear
# single-person headshot picked by eye from the folder's contact sheet.
CHOSEN: dict[str, str] = {
    "andre_russell": "86273abeb6.jpg", "rashid_khan": "857dafe41c.jpg", "jos_buttler": "30b006d0e2.jpg",
    "nicholas_pooran": "94d2f95113.jpg", "thisara_perera": "760eee71d6.jpg", "shakib_al_hasan": "2fd9b6608b.jpg",
    "dale_steyn": "057eb26764.jpg", "isuru_udana": "23a1300887.jpg", "lasith_malinga": "09994a2a6d.jpg",
    "shoaib_malik": "4beabcf4da.jpg", "jp_duminy": "74dc06bb95.jpg", "moeen_ali": "a98eb6db18.jpg",
    "ms_dhoni": "15192e31b8.jpg", "ravindra_jadeja": "9b2be22f93.jpg", "pat_cummins": "71ef302734.jpg",
    "jasprit_bumrah": "d33faa48ba.jpg", "david_warner": "4d7c9de065.jpg", "rohit_sharma": "801d34c940.jpg",
}


def jpeg_size(path: Path) -> tuple[int, int] | None:
    """(width, height) from the JPEG SOF marker -- standard library only."""
    data = path.read_bytes()
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2 : i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[i + 5 : i + 9])
            return width, height
        i += 2 + length
    return None


def pick_image(folder: Path) -> Path | None:
    """Prefer a portrait-ish photo (aspect 0.6-1.25), at least 200px on its short side
    and under 200 KB (a small avatar file); among those the sharpest (largest short
    side). Falls back to the largest decodable image."""
    candidates = []
    for f in sorted(folder.glob("*.jpg")):
        size = jpeg_size(f)
        if size is None:
            continue
        w, h = size
        candidates.append((f, w, h, f.stat().st_size))
    if not candidates:
        return None
    good = [c for c in candidates if 0.6 <= c[1] / c[2] <= 1.25 and min(c[1], c[2]) >= 200 and c[3] <= 200_000]
    pool = good or candidates
    return max(pool, key=lambda c: (min(c[1], c[2]), -c[3]))[0]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    src_root = Path(argv[1])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.jpg"):
        old.unlink()
    entries = []
    for folder, (player_id, name) in sorted(PLAYERS.items(), key=lambda kv: kv[1][1]):
        directory = src_root / folder
        if not directory.is_dir():
            print(f"  skip {folder}: folder missing")
            continue
        chosen = directory / CHOSEN[folder] if folder in CHOSEN else pick_image(directory)
        if chosen is None or not chosen.exists():
            print(f"  skip {folder}: no usable image")
            continue
        shutil.copyfile(chosen, OUT_DIR / f"{player_id}.jpg")
        entries.append((player_id, name, folder, chosen.name))
    lines = [
        "/**",
        " * Player image mapping: Cricsheet `player_id` -> image URL. GENERATED by",
        " * scripts/import_player_images.py from a local photo archive (one image per player,",
        " * copied to frontend/public/players/<player_id>.jpg) -- re-run that script rather than",
        " * editing by hand. Players without an entry show an initials avatar, and a missing or",
        " * broken file falls back to initials too (PlayerAvatar).",
        " */",
        "const PLAYER_IMAGES = {",
        *[f"  '{pid}': '/players/{pid}.jpg', // {name} ({folder}/{image})" for pid, name, folder, image in entries],
        "}",
        "",
        "export function playerImageUrl(playerId) {",
        "  return (playerId && PLAYER_IMAGES[playerId]) || null",
        "}",
        "",
    ]
    MAP_FILE.write_text("\n".join(lines), encoding="utf-8")
    print(f"imported {len(entries)} player images -> {OUT_DIR.relative_to(REPO)}; mapping -> {MAP_FILE.relative_to(REPO)}")
    for folder, why in EXCLUDED.items():
        print(f"  excluded {folder}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
