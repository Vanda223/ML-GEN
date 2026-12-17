import json
import re
import zipfile
from pathlib import Path
import mlgen_engine as eng


def parse_hero_list(file_list_json):
  files = json.loads(file_list_json)
  heroes = {}
  pat = re.compile(r"^hero_([a-z0-9]+)_(skin\d+)(?:_add)?\.unity3d$", re.I)
  for fn in files:
    m = pat.match(fn)
    if not m:
      continue
    code = m.group(1).lower()
    slot = m.group(2).lower()
    heroes.setdefault(code, set()).add(slot)

  out = []
  for code in sorted(heroes.keys()):
    skins = sorted(heroes[code], key=lambda s: int(re.sub(r"\D", "", s) or 0))
    out.append({
        "code": code,
        "name": code.capitalize(),
        "skins": skins,
    })
  return json.dumps(out)


def build_skin_pack(stage_assets_str, stage_out_str, hero_code, target_sk, zip_dst_str):
  try:
    assets_root = Path(stage_assets_str)
    pack_dir = Path(stage_out_str)
    pack_dir.mkdir(parents=True, exist_ok=True)
    used_cabs = set()
    patched = 0

    # 1. Model 3D (h/)
    h_dir = assets_root / "Art/android/h"
    if h_dir.exists():
      base_cands = [
          h_dir / f"hero_{hero_code}_{target_sk}_add.unity3d",
          h_dir / f"hero_{hero_code}_{target_sk}.unity3d",
      ]
      slots = [
          (f"hero_{hero_code}_skin.unity3d", base_cands),
          (f"hero_{hero_code}_skin_high_add.unity3d", [h_dir / f"hero_{hero_code}_{target_sk}_high_add.unity3d"] + base_cands),
          (f"hero_{hero_code}_skin_extlow_add.unity3d", [h_dir / f"hero_{hero_code}_{target_sk}_extlow_add.unity3d"] + base_cands),
          (f"hero_{hero_code}_skin_shadow_high_add.unity3d", [h_dir / f"hero_{hero_code}_{target_sk}_shadow_high_add.unity3d"]),
      ]
      for def_name, cands in slots:
        orig_f = h_dir / def_name
        src_f = next((c for c in cands if c.exists()), None)
        if src_f and (orig_f.exists() or def_name.endswith("_skin.unity3d")):
          eng.patch_bundle_to_default(
              src_f,
              orig_f if orig_f.exists() else None,
              pack_dir / "Art/android/h" / def_name,
              target_sk,
              {},
              used_cabs,
          )
          patched += 1

    # 2. Efek Skill (a..z + zzp1/zzp2)
    art_base = assets_root / "Art/android"
    if art_base.exists():
      for sub in sorted(art_base.iterdir()):
        if not sub.is_dir() or sub.name == "h":
          continue
        for f in sub.iterdir():
          low = f.name.lower()
          if f"_{target_sk}_" not in low and f"_{target_sk}." not in low:
            continue
          base_eq = re.sub(rf"_{re.escape(target_sk)}(_add)?\.unity3d$", ".unity3d", f.name, flags=re.I)
          orig_fx = sub / base_eq
          if orig_fx.exists():
            eng.patch_bundle_to_default(
                f,
                orig_fx,
                pack_dir / "Art/android" / sub.name / base_eq,
                target_sk,
                {},
                used_cabs,
            )
            patched += 1

    # 3. Kemas ZIP siap ekstrak
    zp = Path(zip_dst_str)
    zp.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as zf:
      for pf in sorted(pack_dir.rglob("*")):
        if pf.is_file():
          zf.write(pf, arcname=pf.relative_to(pack_dir).as_posix())

    return json.dumps({"ok": True, "patched": patched, "zip_path": str(zp)})
  except Exception as e:
    return json.dumps({"ok": False, "error": str(e)})
