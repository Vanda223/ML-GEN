import json
import re
import zipfile
from pathlib import Path

IGNORED_CODES = {
    "npc", "creep", "minion", "monster", "boss", "lord", "turtle",
    "tower", "turret", "base", "test", "dummy", "tutorial", "common",
    "effect", "fx", "prop", "item", "pet", "commander",
}

COMMON_HERO_NAMES = {
    "change": "Chang'e",
    "chang_e": "Chang'e",
    "xborg": "X.Borg",
    "x_borg": "X.Borg",
    "yisunshin": "Yi Sun-shin",
    "lapulapu": "Lapu-Lapu",
    "luoyi": "Luo Yi",
    "yuzhong": "Yu Zhong",
    "popol": "Popol and Kupa",
    "popolandkupa": "Popol and Kupa",
    "zhuxin": "Zhu Xin",
    "guinever": "Guinevere",
    "cyclop": "Cyclops",
    "carmila": "Carmilla",
    "dori": "Dori",
    "hirara": "Hirara",
    "marcel": "Marcel",
    "sora": "Sora",
    "obsidia": "Obsidia",
    "zetian": "Zetian",
    "kalea": "Kalea",
    "lukas": "Lukas",
    "suyou": "Suyou",
}


def _load_engine_hero_map():
  mapping = dict(COMMON_HERO_NAMES)
  try:
    import mlgen_engine as eng

    for attr in dir(eng):
      low = attr.lower()
      if not any(k in low for k in ("hero", "codename", "alias", "name")):
        continue
      val = getattr(eng, attr, None)
      if not isinstance(val, dict):
        continue
      for k, v in val.items():
        if isinstance(k, str) and isinstance(v, str) and 1 < len(k) <= 32 and 1 < len(v) <= 48:
          mapping[k.lower()] = v.strip()
        elif isinstance(k, str) and isinstance(v, dict):
          nm = v.get("name") or v.get("display_name") or v.get("hero_name")
          if isinstance(nm, str) and nm.strip():
            mapping[k.lower()] = nm.strip()
  except Exception:
    pass
  return mapping


def _format_hero_name(code, hero_map):
  if code in hero_map:
    return hero_map[code]
  cleaned = re.sub(r"[_-]+", " ", code).strip()
  return " ".join(w.capitalize() for w in cleaned.split())


def parse_hero_list(file_list_json):
  files = json.loads(file_list_json)
  hero_map = _load_engine_hero_map()
  skin_pat = re.compile(r"^hero_([a-z0-9]+)_(skin\d+)(?:_[a-z0-9]+)*\.unity3d$", re.I)
  base_pat = re.compile(r"^hero_([a-z0-9]+)_skin(?![0-9])(?:_[a-z0-9]+)*\.unity3d$", re.I)

  skins_by_code = {}
  has_base = set()

  for fn in files:
    mb = base_pat.match(fn)
    if mb:
      has_base.add(mb.group(1).lower())
      continue
    ms = skin_pat.match(fn)
    if ms:
      code = ms.group(1).lower()
      slot = ms.group(2).lower()
      skins_by_code.setdefault(code, set()).add(slot)

  out = []
  for code, slots in skins_by_code.items():
    if code in IGNORED_CODES:
      continue
    if code not in has_base and code not in hero_map:
      continue
    skins = sorted(slots, key=lambda s: int(re.sub(r"\D", "", s) or 0))
    out.append({
        "code": code,
        "name": _format_hero_name(code, hero_map),
        "skins": skins,
    })

  out.sort(key=lambda item: item["name"].lower())
  return json.dumps(out)


def _try_load_gra_map(eng, assets_root):
  gra_path = assets_root / "Document/android/GameResAlternative.unity3d"
  if not gra_path.exists():
    return {}
  for fn_name in ("parse_gra", "load_gra", "read_gra", "build_gra_map", "get_gra_map"):
    fn = getattr(eng, fn_name, None)
    if callable(fn):
      try:
        res = fn(gra_path)
        if isinstance(res, dict):
          return res
      except Exception:
        pass
  return {}


def build_skin_pack(stage_assets_str, stage_out_str, hero_code, target_sk, zip_dst_str):
  try:
    import mlgen_engine as eng

    assets_root = Path(stage_assets_str)
    pack_dir = Path(stage_out_str)
    pack_dir.mkdir(parents=True, exist_ok=True)
    used_cabs = set()
    gra_map = _try_load_gra_map(eng, assets_root)
    patched = 0

    # 1. Patch SEMUA slot model 3D default yang benar-benar ada di Art/android/h/
    h_dir = assets_root / "Art/android/h"
    if h_dir.exists():
      base_re = re.compile(rf"^hero_{re.escape(hero_code)}_skin(?![0-9])(.*)\.unity3d$", re.I)
      fallback_srcs = [
          h_dir / f"hero_{hero_code}_{target_sk}_add.unity3d",
          h_dir / f"hero_{hero_code}_{target_sk}.unity3d",
          h_dir / f"hero_{hero_code}_{target_sk}_high_add.unity3d",
      ]

      base_files = sorted([p for p in h_dir.iterdir() if p.is_file() and base_re.match(p.name)])
      if not base_files:
        # Fallback jika file base default belum ditemukan di daftar
        primary_src = next((c for c in fallback_srcs if c.exists()), None)
        if primary_src:
          eng.patch_bundle_to_default(
              primary_src,
              None,
              pack_dir / "Art/android/h" / f"hero_{hero_code}_skin.unity3d",
              target_sk,
              gra_map,
              used_cabs,
          )
          patched += 1
      else:
        for orig_f in base_files:
          m = base_re.match(orig_f.name)
          suf = m.group(1) if m else ""
          cands = [h_dir / f"hero_{hero_code}_{target_sk}{suf}.unity3d"]
          if suf.endswith("_add"):
            cands.append(h_dir / f"hero_{hero_code}_{target_sk}{suf[:-4]}.unity3d")
          elif suf:
            cands.append(h_dir / f"hero_{hero_code}_{target_sk}{suf}_add.unity3d")
          if "shadow" not in suf.lower():
            cands.extend(fallback_srcs)

          src_f = next((c for c in cands if c.exists()), None)
          if src_f:
            eng.patch_bundle_to_default(
                src_f,
                orig_f,
                pack_dir / "Art/android/h" / orig_f.name,
                target_sk,
                gra_map,
                used_cabs,
            )
            patched += 1

    # 2. Patch efek skill (pertahankan akhiran _add / kualitas sesuai file asli)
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
                gra_map,
                used_cabs,
            )
            patched += 1

    # 3. Hanya buat ZIP jika diminta (kosong saat direct install Root/Shizuku)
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
