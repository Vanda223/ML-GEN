import ast
import json
import re
import zipfile
from pathlib import Path

CLI_ENGINE_FILE = Path("/sdcard/Download/ml_gen.py")

FALLBACK_CANONICAL = {
    "gongjianshou": "Miya", "miya": "Miya",
    "fuwang": "Balmond", "berserk": "Balmond", "balmond": "Balmond",
    "shikongjianhao": "Saber", "saber": "Saber",
    "xixuegui": "Alice", "alice": "Alice",
    "nana": "Nana",
    "snow": "Tigreal", "tigreal": "Tigreal",
    "alucard": "Alucard",
    "pofa": "Karina", "karina": "Karina",
    "newxiongmao": "Akai", "xiongmao": "Akai", "akai": "Akai",
    "franco": "Franco",
    "newchuanzhang": "Bane", "bane": "Bane",
    "qiuyuan": "Bruno", "bruno": "Bruno",
    "cowboy": "Clint", "clint": "Clint",
    "angel": "Rafaela", "rafaela": "Rafaela",
    "cici": "Cici",
    "dori": "Dori",
    "ixia": "Ixia",
    "lukas": "Lukas",
    "wuzetian": "Wu Zetian",
}

FALLBACK_SUBFORM = {
    "assassint": "Natalia",
    "kagura_afterimage": "Kagura",
    "nextxiaorenou": "Sun",
    "haiyuan": "Yi Sun-shin",
    "greckon": "Grock",
    "ashura": "Martis",
    "birdnext": "Kaja",
    "dabird": "Kaja",
    "bird": "Kaja",
    "thamus": "Thamuz",
    "lanebote": "Harith",
    "guinevere_afterimage": "Guinevere",
    "dragon": "Ling",
    "baolishaonv": "Lylia",
    "baozhafashi_afterimage": "Lylia",
    "baozhafashi": "Lylia",
    "beilanita": "Benedetta",
    "blackdragon": "Yu Zhong",
    "evilgirl": "Alice",
}

FALLBACK_NON_HERO = {
    "lord", "turtle", "tower", "crystal", "creep", "minion", "buff",
    "redbuff", "bluebuff", "dummy", "monster", "boss", "crab", "eye",
    "base", "fountain", "nexus", "spawn", "npc", "pet", "test", "demo",
    "gm", "tutorial", "trap", "ward", "robot", "goblin", "wolf", "bear",
    "spirit", "lithowanderer", "car_guard", "guard", "warrior", "werewolf",
    "alchemist", "assassin", "birdman", "couplemage", "desertwarrior",
    "digger", "entropy", "feiden", "feilun", "fireman", "hirara",
    "huatufashi", "hulu", "idun", "jimmy", "jubi", "kamila", "kongfu",
    "kuba", "kyanzittha", "lanbote", "moshushi", "munaiyi", "munaiyiball",
    "newfiremagic", "walundina", "windmagic", "ying", "zeo", "zhaoyun",
    "chargingshooter", "chloe", "cirrus", "cirrus_control", "cirrus_cloud",
    "bbsheshou", "diyasi", "fashutanke",
}

_DB_CACHE = None


def _extract_dict_entries(node, src_lines):
  out = {}
  if isinstance(node, ast.Dict):
    for k_node, v_node in zip(node.keys, node.values):
      if k_node is None or v_node is None:
        continue
      try:
        k = ast.literal_eval(k_node)
        v = ast.literal_eval(v_node)
        if isinstance(k, str) and isinstance(v, str):
          out[k.lower()] = v.strip()
      except Exception:
        pass
  if not out and hasattr(node, "lineno") and hasattr(node, "end_lineno"):
    block = "\n".join(src_lines[node.lineno - 1 : node.end_lineno])
    for m in re.finditer(r"""["']([a-z0-9_]+)["']\s*:\s*["']([^"'\r\n]+)["']""", block, re.I):
      out[m.group(1).lower()] = m.group(2).strip()
  return out


def _extract_skin_entries(node, src_lines):
  out = {}
  if isinstance(node, ast.Dict):
    for k_node, v_node in zip(node.keys, node.values):
      if k_node is None or v_node is None:
        continue
      try:
        k = ast.literal_eval(k_node)
        v = ast.literal_eval(v_node)
        if isinstance(k, tuple) and len(k) == 2 and isinstance(v, str):
          out[(str(k[0]).lower(), str(k[1]).lower())] = v.strip()
      except Exception:
        pass
  if not out and hasattr(node, "lineno") and hasattr(node, "end_lineno"):
    block = "\n".join(src_lines[node.lineno - 1 : node.end_lineno])
    for m in re.finditer(
        r"""\(\s*["']([a-z0-9_]+)["']\s*,\s*["'](skin\d+)["']\s*\)\s*:\s*["']([^"'\r\n]+)["']""",
        block,
        re.I,
    ):
      out[(m.group(1).lower(), m.group(2).lower())] = m.group(3).strip()
  return out


def _extract_set_entries(node, src_lines):
  out = set()
  try:
    val = ast.literal_eval(node)
    if isinstance(val, (set, frozenset, tuple, list)):
      out.update(str(x).lower() for x in val)
      return out
  except Exception:
    pass
  if hasattr(node, "lineno") and hasattr(node, "end_lineno"):
    block = "\n".join(src_lines[node.lineno - 1 : node.end_lineno])
    for m in re.finditer(r"""["']([a-z0-9_]+)["']""", block, re.I):
      out.add(m.group(1).lower())
  return out


def _load_cli_databases():
  global _DB_CACHE
  if _DB_CACHE is not None:
    return _DB_CACHE

  canonical = dict(FALLBACK_CANONICAL)
  subform = dict(FALLBACK_SUBFORM)
  non_hero = set(FALLBACK_NON_HERO)
  skin_names = {}

  if CLI_ENGINE_FILE.exists():
    try:
      src = CLI_ENGINE_FILE.read_text(encoding="utf-8", errors="replace")
      src_lines = src.splitlines()
      tree = ast.parse(src)
      for node in tree.body:
        if not isinstance(node, ast.Assign):
          continue
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if "CANONICAL_HERO_MAP" in names:
          canonical.update(_extract_dict_entries(node.value, src_lines))
        elif "SUBFORM_TO_HERO" in names:
          subform.update(_extract_dict_entries(node.value, src_lines))
        elif "NON_HERO_CODES" in names:
          non_hero.update(_extract_set_entries(node.value, src_lines))
        elif "SKIN_NAMES" in names:
          skin_names.update(_extract_skin_entries(node.value, src_lines))
    except Exception:
      pass

  _DB_CACHE = (canonical, subform, non_hero, skin_names)
  return _DB_CACHE


def _is_non_hero_code(c, subform, non_hero):
  if c in subform or c in non_hero:
    return True
  if c.startswith("classic"):
    return True
  if any(tok in c for tok in ("afterimage", "bianshen", "weapon", "cloak", "puppet", "clone", "turret", "minion", "creep", "dapaotai", "xiaopaotai")):
    return True
  if c.endswith(("next", "_shou", "_control", "_sub")):
    return True
  return False


def _resolve_skin_title(code_low, disp_low, slot_low, skin_names):
  m = re.search(r"(\d+)$", slot_low)
  sk_num = int(m.group(1)) if m else 0
  default_lbl = f"Skin {sk_num:02d}" if sk_num else slot_low.upper()

  for key_code in (code_low, disp_low):
    val = skin_names.get((key_code, slot_low))
    if val:
      return val
    if sk_num > 0:
      val_unpadded = skin_names.get((key_code, f"skin{sk_num}"))
      if val_unpadded:
        return val_unpadded
  return default_lbl


def parse_hero_list(file_list_json):
  files = json.loads(file_list_json)
  canonical, subform, non_hero, skin_names = _load_cli_databases()

  skin_pat = re.compile(r"^hero_([a-z0-9_]+?)_(skin\d+)(?:_[a-z0-9_]+)?\.unity3d$", re.I)
  base_pat = re.compile(r"^hero_([a-z0-9_]+?)_skin(?![0-9])(?:_[a-z0-9_]+)?\.unity3d$", re.I)

  raw_skins = {}
  base_codes = set()

  for fn in files:
    mb = base_pat.match(fn)
    if mb:
      base_codes.add(mb.group(1).lower())
      continue
    ms = skin_pat.match(fn)
    if ms:
      c = ms.group(1).lower()
      slot = ms.group(2).lower()
      m_num = re.search(r"(\d+)", slot)
      if m_num and 1 <= int(m_num.group(1)) < 40:
        raw_skins.setdefault(c, set()).add(slot)

  merged = {}
  for c, slots in raw_skins.items():
    if c in subform or c in non_hero or _is_non_hero_code(c, subform, non_hero):
      continue
    if c not in canonical:
      continue

    disp = canonical[c]
    key = disp.lower()
    if key not in merged:
      merged[key] = {
          "code": c,
          "name": disp,
          "slots": set(slots),
      }
    else:
      merged[key]["slots"].update(slots)

  out = []
  for entry in sorted(merged.values(), key=lambda x: x["name"].lower()):
    if not entry["slots"]:
      continue
    code_low = entry["code"]
    disp_low = entry["name"].lower()
    sorted_slots = sorted(entry["slots"], key=lambda s: int(re.sub(r"\D", "", s) or 0))
    skins_payload = [
        {
            "slot": sl,
            "title": _resolve_skin_title(code_low, disp_low, sl, skin_names),
        }
        for sl in sorted_slots
    ]
    out.append({
        "code": code_low,
        "name": entry["name"],
        "skins": skins_payload,
    })

  return json.dumps(out)


def build_skin_pack(stage_assets_str, stage_out_str, hero_code, target_sk, zip_dst_str):
  try:
    import mlgen_engine as eng

    assets_root = Path(stage_assets_str)
    pack_dir = Path(stage_out_str)
    pack_dir.mkdir(parents=True, exist_ok=True)
    used_cabs = set()
    patched = 0

    h_dir = assets_root / "Art/android/h"
    if h_dir.exists():
      base_cands = [
          h_dir / f"hero_{hero_code}_{target_sk}_add.unity3d",
          h_dir / f"hero_{hero_code}_{target_sk}.unity3d",
          h_dir / f"hero_{hero_code}_{target_sk}_high_add.unity3d",
      ]
      slots = [
          (f"hero_{hero_code}_skin.unity3d", base_cands),
          (f"hero_{hero_code}_skin_high_add.unity3d", [h_dir / f"hero_{hero_code}_{target_sk}_high_add.unity3d"] + base_cands),
          (f"hero_{hero_code}_skin_extlow_add.unity3d", [h_dir / f"hero_{hero_code}_{target_sk}_extlow_add.unity3d"] + base_cands),
          (f"hero_{hero_code}_skin_shadow_high_add.unity3d", [h_dir / f"hero_{hero_code}_{target_sk}_shadow_high_add.unity3d"]),
          (f"hero_{hero_code}_shou_skin.unity3d", [
              h_dir / f"hero_{hero_code}_shou_{target_sk}_add.unity3d",
              h_dir / f"hero_{hero_code}_shou_{target_sk}.unity3d",
          ]),
          (f"hero_{hero_code}_shou_skin_high_add.unity3d", [
              h_dir / f"hero_{hero_code}_shou_{target_sk}_high_add.unity3d",
              h_dir / f"hero_{hero_code}_shou_{target_sk}_add.unity3d",
          ]),
      ]
      for def_name, cands in slots:
        orig_f = h_dir / def_name
        src_f = next((c for c in cands if c.exists()), None)
        if src_f and orig_f.exists():
          eng.patch_bundle_to_default(
              src_f,
              orig_f,
              pack_dir / "Art/android/h" / def_name,
              target_sk,
              {},
              used_cabs,
          )
          patched += 1

    art_base = assets_root / "Art/android"
    if art_base.exists():
      sk_re = re.compile(rf"_{re.escape(target_sk)}(?=[._])", re.I)
      for sub in sorted(art_base.iterdir()):
        if not sub.is_dir() or sub.name == "h":
          continue
        for f in sorted(sub.iterdir()):
          if not f.is_file() or not sk_re.search(f.name):
            continue
          cand_same = sk_re.sub("", f.name)
          cand_no_add = re.sub(r"_add\.unity3d$", ".unity3d", cand_same, flags=re.I)
          cand_with_add = (
              cand_same
              if cand_same.lower().endswith("_add.unity3d")
              else re.sub(r"\.unity3d$", "_add.unity3d", cand_same, flags=re.I)
          )

          matched_orig = None
          for cname in (cand_same, cand_with_add, cand_no_add):
            p_orig = sub / cname
            if p_orig.exists() and p_orig.name.lower() != f.name.lower():
              matched_orig = p_orig
              break

          if matched_orig:
            eng.patch_bundle_to_default(
                f,
                matched_orig,
                pack_dir / "Art/android" / sub.name / matched_orig.name,
                target_sk,
                {},
                used_cabs,
            )
            patched += 1

    zip_out = ""
    if zip_dst_str:
      zp = Path(zip_dst_str)
      zp.parent.mkdir(parents=True, exist_ok=True)
      with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as zf:
        for pf in sorted(pack_dir.rglob("*")):
          if pf.is_file():
            zf.write(pf, arcname=pf.relative_to(pack_dir).as_posix())
      zip_out = str(zp)

    return json.dumps({"ok": True, "patched": patched, "zip_path": zip_out})
  except Exception as e:
    return json.dumps({"ok": False, "error": str(e)})
