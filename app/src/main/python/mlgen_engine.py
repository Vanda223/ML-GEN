import json
import os
import re
import shutil
import struct
import sys
import types
import uuid
import zipfile
from pathlib import Path


def _stub_fmod_toolkit():
  if "fmod_toolkit" in sys.modules:
    return
  mod = types.ModuleType("fmod_toolkit")
  def _missing(*args, **kwargs):
    raise RuntimeError("fmod_toolkit tidak tersedia di Android/Termux")
  for _fn in ("get_pyfmodex_system_instance", "raw_to_wav", "sound_to_wav", "subsound_to_wav"):
    setattr(mod, _fn, _missing)
  def _getattr(name):
    if name.startswith("__"):
      raise AttributeError(name)
    return _missing
  mod.__getattr__ = _getattr
  sys.modules["fmod_toolkit"] = mod


_stub_fmod_toolkit()

try:
  import UnityPy
  from UnityPy.enums import TextureFormat
except ImportError:
  UnityPy = None
  TextureFormat = None

try:
  from PIL import Image
except ImportError:
  Image = None

VERIFIED_SKIN_SLOTS = {
    "fanny": {
        "skin01": "Campus Youth",
        "skin02": "Punk Princess",
        "skin03": "Skylark",
        "skin04": "Royal Cavalry",
        "skin05": "Lifeguard",
        "skin06": "Lightborn - Ranger",
        "skin07": "Christmas Carnival",
        "skin08": "Imperial Warrior",
        "skin09": "Blade of Kibou (Aspirants)",
        "skin10": "Heart Afloat",
        "skin11": "Mikasa (AoT)",
        "skin12": "Galactic Starhawk",
        "skin13": "P.ACE Fanny",
    },
    "kaijiacike": {
        "skin01": "Mask of the Immortal",
        "skin02": "Sasuke Uchiha",
    },
    "suyou": {
        "skin01": "Mask of the Immortal",
        "skin02": "Sasuke Uchiha",
    },
}


def resolve_assets_root():
  candidates = [
      Path("/sdcard/Android/data/com.mobile.legends/files/dragon2017/assets"),
      Path("/storage/emulated/0/Android/data/com.mobile.legends/files/dragon2017/assets"),
      Path("/data/media/0/Android/data/com.mobile.legends/files/dragon2017/assets"),
      Path("/sdcard/Download/MLBB_Assets"),
  ]
  for cand in candidates:
    try:
      h_sub = cand / "Art/android/h"
      if h_sub.exists():
        with os.scandir(h_sub) as it:
          if next(it, None) is not None:
            return cand
    except (PermissionError, OSError):
      continue
  return Path("/sdcard/Download/MLBB_Assets")


def get_clean_source(assets_root, rel_path):
  rel = Path(rel_path)
  if "com.mobile.legends" in str(assets_root):
    bak_f = Path("/sdcard/Download/.mlgen_orig_backup") / rel
    if bak_f.exists():
      return bak_f
  return assets_root / rel


def ensure_clean_backup(assets_root, rel_path):
  rel = Path(rel_path)
  live_f = assets_root / rel
  if "com.mobile.legends" not in str(assets_root):
    return live_f
  bak_root = Path("/sdcard/Download/.mlgen_orig_backup")
  bak_f = bak_root / rel
  if bak_f.exists():
    return bak_f
  if live_f.exists():
    bak_f.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(live_f, bak_f)
  else:
    bak_root.mkdir(parents=True, exist_ok=True)
    added_log = bak_root / ".added_files.json"
    try:
      added = json.loads(added_log.read_text(encoding="utf-8")) if added_log.exists() else []
    except Exception:
      added = []
    rel_str = rel.as_posix()
    if rel_str not in added:
      added.append(rel_str)
      added_log.write_text(json.dumps(added), encoding="utf-8")
  return live_f


def install_pack_direct(pack_dir, assets_root, clr, C_GREEN, C_YELLOW):
  try:
    st = assets_root.stat()
    uid, gid = st.st_uid, st.st_gid
  except Exception:
    uid, gid = -1, -1
  copied = 0
  for f in pack_dir.rglob("*"):
    if not f.is_file():
      continue
    rel = f.relative_to(pack_dir)
    ensure_clean_backup(assets_root, rel)
    dst = assets_root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(f, dst)
    if hasattr(os, "chown") and os.geteuid() == 0 and uid >= 0:
      try:
        os.chown(dst, uid, gid)
        os.chmod(dst, 0o664)
      except Exception:
        pass
    copied += 1
  print(clr(f"  Terpasang langsung ke MLBB ({copied} file)!", C_GREEN))


def install_pack_root(pack_dir, assets_root, clr, C_GREEN, C_YELLOW, C_RED):
  import shlex
  import subprocess

  target_assets = assets_root if "com.mobile.legends" in str(assets_root) else None
  if target_assets is None:
    for cand in (
        Path("/sdcard/Android/data/com.mobile.legends/files/dragon2017/assets"),
        Path("/storage/emulated/0/Android/data/com.mobile.legends/files/dragon2017/assets"),
        Path("/data/media/0/Android/data/com.mobile.legends/files/dragon2017/assets"),
    ):
      try:
        if cand.exists():
          target_assets = cand
          break
      except PermissionError:
        target_assets = cand
        break

  if target_assets is not None:
    try:
      if (target_assets / "Art").exists() and os.access(target_assets, os.W_OK):
        install_pack_direct(pack_dir, target_assets, clr, C_GREEN, C_YELLOW)
        return True
    except PermissionError:
      pass

  if shutil.which("su"):
    py_bin = sys.executable or "python"
    code_str = (
        "import sys; sys.path.insert(0, '/sdcard/Download'); "
        "from pathlib import Path; import mlgen_engine as m; "
        "ar = m.resolve_assets_root(); "
        "assert 'com.mobile.legends' in str(ar), 'Folder dragon2017/assets tidak ditemukan'; "
        f"m.install_pack_direct(Path({str(pack_dir)!r}), ar, lambda t, c='': t, '', '')"
    )
    env_path = os.environ.get("PATH", "")
    env_ld = os.environ.get("LD_LIBRARY_PATH", "")
    cmd = (
        f"env PATH={shlex.quote(env_path)} LD_LIBRARY_PATH={shlex.quote(env_ld)} "
        f"{shlex.quote(py_bin)} -c {shlex.quote(code_str)}"
    )
    res = subprocess.run(["su", "-c", cmd], capture_output=True, text=True)
    if res.returncode == 0:
      out_lines = [ln for ln in (res.stdout or "").splitlines() if ln.strip()]
      if out_lines:
        for ln in out_lines:
          print(clr(ln, C_GREEN))
      else:
        print(clr("  Terpasang langsung ke folder dragon2017/assets!", C_GREEN))
      return True
    err_lines = [ln for ln in ((res.stderr or "") + chr(10) + (res.stdout or "")).splitlines() if ln.strip()]
    print(clr(f"  [ERR ROOT] Gagal pasang via su: {err_lines[-1] if err_lines else 'akses ditolak'}", C_RED))
    return False

  print(clr("  [ERR ROOT] Akses root (su) tidak tersedia. Gunakan file ZIP untuk pasang manual.", C_RED))
  return False


def _load_env_bytes(bundle_path):
  return UnityPy.load(Path(bundle_path).read_bytes())


def _iter_container_pairs(cont):
  if isinstance(cont, dict):
    return list(cont.items()), True
  if isinstance(cont, list):
    out = []
    for item in cont:
      if isinstance(item, (list, tuple)) and len(item) >= 2:
        out.append((item[0], item[1]))
    return out, False
  return [], False


def _extract_pptr(val):
  if isinstance(val, dict):
    a = val.get("asset")
    if isinstance(a, dict):
      return a.get("m_FileID", -1), a.get("m_PathID", 0)
  ap = getattr(val, "asset", None)
  if ap is not None:
    return getattr(ap, "file_id", -1), getattr(ap, "path_id", 0)
  return -1, 0


def _collect_global_art_cabs(assets_root):
  cabs = set()
  if UnityPy is None:
    return cabs
  candidates = []
  for rel in ("Art/android", "AstcInPack/Art/android"):
    d = assets_root / rel
    if d.exists():
      candidates.extend(f for f in d.iterdir() if f.is_file() and f.name.lower().endswith(".unity3d"))
    sd = d / "s"
    if sd.exists():
      candidates.extend(
          f for f in sd.iterdir()
          if f.is_file() and f.name.lower().endswith(".unity3d")
          and any(tok in f.name.lower() for tok in ("shadervariant", "basedepend"))
      )
  for f in candidates:
    try:
      env = _load_env_bytes(f)
      for k in env.file.files.keys():
        if k.startswith("CAB-") and "." not in k:
          cabs.add(k.lower())
    except Exception:
      pass
  return cabs


def _get_direct_child_gos(go_obj, objs_by_pid):
  out = []
  try:
    gt = go_obj.read_typetree()
    tr_pid = None
    for c in gt.get("m_Component", []):
      cp = c.get("component", {})
      pid = cp.get("m_PathID", 0)
      if cp.get("m_FileID", 0) == 0 and pid in objs_by_pid and objs_by_pid[pid].type.name == "Transform":
        tr_pid = pid
        break
    if tr_pid is None:
      return out
    trt = objs_by_pid[tr_pid].read_typetree()
    for ch in trt.get("m_Children", []):
      cpid = ch.get("m_PathID", 0)
      if ch.get("m_FileID", 0) == 0 and cpid in objs_by_pid:
        ctrt = objs_by_pid[cpid].read_typetree()
        gpp = ctrt.get("m_GameObject", {})
        gpid = gpp.get("m_PathID", 0)
        if gpp.get("m_FileID", 0) == 0 and gpid in objs_by_pid:
          cgo = objs_by_pid[gpid]
          try:
            cname = getattr(cgo.read(), "m_Name", "") or ""
          except Exception:
            cname = cgo.read_typetree().get("m_Name", "") or ""
          out.append((cname, cgo))
  except Exception:
    pass
  return out


def _sync_prefab_names(root_obj, orig_info, orig_main, objs_by_pid, target_sk):
  if not orig_info or not orig_main:
    return
  target_root_name = orig_info["root_names"].get(orig_main)
  src_root_name = ""
  try:
    src_root_name = getattr(root_obj.read(), "m_Name", "") or ""
  except Exception:
    pass
  if target_root_name:
    _rename_obj_safe(root_obj, target_root_name)

  orig_children = orig_info.get("root_children", {}).get(orig_main, [])
  if not orig_children:
    return
  src_children = _get_direct_child_gos(root_obj, objs_by_pid)
  if not src_children:
    return

  if len(orig_children) == 1 and len(src_children) == 1:
    sc_name, sc_obj = src_children[0]
    oc_name = orig_children[0]
    if sc_name != oc_name and (
        oc_name == target_root_name
        or (target_sk and target_sk.lower() in sc_name.lower())
        or (src_root_name and sc_name.lower() == src_root_name.lower())
    ):
      _rename_obj_safe(sc_obj, oc_name)
    return

  for sc_name, sc_obj in src_children:
    if (target_sk and target_sk.lower() in sc_name.lower()) or (src_root_name and sc_name.lower() == src_root_name.lower()):
      if target_root_name and target_root_name in orig_children:
        _rename_obj_safe(sc_obj, target_root_name)
      elif target_sk:
        cand1 = re.sub(rf"_{re.escape(target_sk)}(_add)?", "_skin", sc_name, flags=re.I)
        cand2 = re.sub(rf"_{re.escape(target_sk)}(_add)?", "", sc_name, flags=re.I)
        for cand in (cand1, cand2):
          if cand in orig_children:
            _rename_obj_safe(sc_obj, cand)
            break


def inspect_bundle(bundle_path):
  info = {
      "cab": None,
      "ab_name": None,
      "ab_bundle_name": None,
      "containers": [],
      "root_names": {},
      "root_children": {},
      "exts": [],
  }
  if UnityPy is None or not bundle_path or not Path(bundle_path).exists():
    return info
  try:
    env = _load_env_bytes(bundle_path)
    cabs = [k for k in env.file.files.keys() if k.startswith("CAB-") and "." not in k]
    info["cab"] = cabs[0] if cabs else None
    for fo in env.file.files.values():
      if hasattr(fo, "externals"):
        for ext in fo.externals:
          ep = getattr(ext, "path", "")
          if ep:
            info["exts"].append(ep.lower())
    objs_by_pid = {o.path_id: o for o in env.objects}
    for obj in env.objects:
      if obj.type.name == "AssetBundle":
        try:
          tree = obj.read_typetree()
          info["ab_name"] = tree.get("m_Name")
          info["ab_bundle_name"] = tree.get("m_AssetBundleName")
          pairs, _ = _iter_container_pairs(tree.get("m_Container"))
        except Exception:
          ab = obj.read()
          info["ab_name"] = getattr(ab, "m_Name", None) or getattr(ab, "name", None)
          info["ab_bundle_name"] = getattr(ab, "m_AssetBundleName", None)
          pairs, _ = _iter_container_pairs(getattr(ab, "m_Container", []))
        for k, v in pairs:
          if isinstance(k, str):
            info["containers"].append(k)
            fid, pid = _extract_pptr(v)
            if fid == 0 and pid and pid in objs_by_pid:
              root_o = objs_by_pid[pid]
              try:
                td = root_o.read()
                tname = getattr(td, "m_Name", "") or getattr(td, "name", "")
                if tname:
                  info["root_names"][k] = tname
              except Exception:
                pass
              if root_o.type.name == "GameObject":
                ch = [cn for cn, _ in _get_direct_child_gos(root_o, objs_by_pid)]
                if ch:
                  info["root_children"][k] = ch
        break
  except Exception:
    pass
  return info


def _pick_main_key(keys):
  if not keys:
    return None
  for k in keys:
    if isinstance(k, str) and k.lower().endswith(".prefab"):
      return k
  return keys[0]


def _make_unique_cab(preferred, src_cab, used_cabs):
  if (
      preferred
      and preferred != src_cab
      and len(preferred) == 36
      and preferred.startswith("CAB-")
      and preferred not in used_cabs
  ):
    used_cabs.add(preferred)
    return preferred
  while True:
    c = f"CAB-{uuid.uuid4().hex}"
    if c != src_cab and c not in used_cabs:
      used_cabs.add(c)
      return c


def _relocate_blocks_info_to_front(raw):
  try:
    if not raw.startswith(b"UnityFS\x00"):
      return raw
    i = 8
    ver = struct.unpack_from(">I", raw, i)[0]
    i += 4
    i = raw.index(b"\x00", i) + 1
    i = raw.index(b"\x00", i) + 1
    size_pos = i
    fsize, ci, ui, flags = struct.unpack_from(">QIII", raw, i)
    flags_pos = size_pos + 16
    i = size_pos + 20
    if ver >= 7 and (i % 16) != 0:
      i += 16 - (i % 16)
    if (flags & 0x80) == 0 or (flags & 0x200) != 0:
      return raw
    if ci <= 0 or ci > len(raw) - i:
      return raw
    blocks_info = raw[len(raw) - ci :]
    data_blocks = raw[i : len(raw) - ci]
    new_flags = flags & ~0x80
    hdr = raw[:flags_pos] + struct.pack(">I", new_flags) + raw[flags_pos + 4 : i]
    out = hdr + blocks_info + data_blocks
    if len(out) == len(raw) and struct.unpack_from(">Q", out, size_pos)[0] == len(out):
      chk = UnityPy.load(out)
      if any(o.type.name == "AssetBundle" for o in chk.objects):
        return out
    return raw
  except Exception:
    return raw


def _save_env_original(env):
  try:
    out_bytes = env.file.save(packer="original")
  except Exception:
    out_bytes = env.file.save(packer="lz4")
  return _relocate_blocks_info_to_front(out_bytes)


def _apply_cab_and_save(env, local_cab_map, dst_file):
  byte_repls = []
  str_repls = []
  for old_c, new_c in local_cab_map.items():
    if old_c and new_c and old_c != new_c:
      str_repls.append((old_c, new_c))
      str_repls.append((old_c.lower(), new_c.lower()))
      if len(old_c) == len(new_c):
        byte_repls.append((old_c.encode("ascii"), new_c.encode("ascii")))
        byte_repls.append((old_c.lower().encode("ascii"), new_c.lower().encode("ascii")))

  has_stream_files = any("." in k and k.startswith("CAB-") for k in env.file.files.keys())

  for fobj in env.file.files.values():
    if str_repls and hasattr(fobj, "externals"):
      for ext in fobj.externals:
        ep = getattr(ext, "path", "")
        if ep:
          for old_s, new_s in str_repls:
            if old_s in ep:
              ep = ep.replace(old_s, new_s)
          ext.path = ep
    if byte_repls and hasattr(fobj, "objects"):
      for obj in fobj.objects.values():
        if obj.type.name in (
            "Texture2D",
            "Cubemap",
            "Texture3D",
            "Texture2DArray",
            "Mesh",
            "AudioClip",
            "VideoClip",
            "AnimationClip",
        ):
          try:
            raw = getattr(obj, "_data", None)
            if not raw:
              raw = obj.get_raw_data()
            changed = False
            for ob, nb in byte_repls:
              if ob in raw:
                raw = raw.replace(ob, nb)
                changed = True
            if changed:
              obj.set_raw_data(raw)
          except Exception:
            pass

  if str_repls:
    new_files = {}
    for fname, fobj in env.file.files.items():
      nfname = fname
      for old_s, new_s in str_repls:
        if old_s in nfname:
          nfname = nfname.replace(old_s, new_s)
      if hasattr(fobj, "name") and isinstance(fobj.name, str):
        for old_s, new_s in str_repls:
          if old_s in fobj.name:
            fobj.name = fobj.name.replace(old_s, new_s)
      new_files[nfname] = fobj
    env.file.files = new_files

  out_bytes = _save_env_original(env)
  dst_file.write_bytes(out_bytes)

  chk = UnityPy.load(out_bytes)
  if not any(o.type.name == "AssetBundle" for o in chk.objects):
    raise RuntimeError("Validasi AssetBundle gagal setelah save")


def _rename_obj_safe(obj, new_name):
  try:
    td = obj.read()
    cur = getattr(td, "m_Name", None)
    if cur is not None and cur != new_name:
      td.m_Name = new_name
      td.save()
      return
  except Exception:
    pass
  try:
    tree = obj.read_typetree()
    if "m_Name" in tree and tree["m_Name"] != new_name:
      tree["m_Name"] = new_name
      obj.save_typetree(tree)
  except Exception:
    pass


def _fnv1_32(s):
  h = 0x811C9DC5
  for b in s.lower().encode("ascii"):
    h = ((h * 0x01000193) & 0xFFFFFFFF) ^ b
  return h


def _read_7bit_str(b, pos):
  length, shift = 0, 0
  while pos < len(b):
    byte = b[pos]
    pos += 1
    length |= (byte & 0x7F) << shift
    if not (byte & 0x80):
      break
    shift += 7
  end = pos + length
  if end > len(b):
    raise ValueError("7bit string out of bounds")
  return b[pos:end].decode("utf-8", errors="replace"), end


def _parse_gra_table(b):
  if not b.startswith(b"$mulonggame_table_1\x00") or len(b) < 29:
    return []
  pos = 21
  rows, cols = struct.unpack_from("<II", b, pos)
  pos += 8
  if cols != 3 or rows > 100000:
    return []
  parsed = []
  for _ in range(rows):
    s1, pos = _read_7bit_str(b, pos)
    if pos + 4 > len(b):
      break
    sid = struct.unpack_from("<I", b, pos)[0]
    pos += 4
    s2, pos = _read_7bit_str(b, pos)
    parsed.append((s1, sid, s2))
  return parsed


def load_skin_gra_mappings(assets_root, hid_num, ui_num):
  """Baca pemetaan resmi efek, event audio (SFX/VO), dan ikon skill dari GameResAlternative.unity3d."""
  res = {
      "table": None,
      "effects": {},   # orig_asset_name -> skin_asset_name
      "events": {},    # fnv1(skin_event) -> fnv1(orig_event)
      "event_names": [],
      "icons": [],     # (def_atlas, def_sprite, skin_atlas, skin_sprite)
  }
  if UnityPy is None or hid_num <= 0:
    return res
  gra_p = get_clean_source(assets_root, "Document/android/GameResAlternative.unity3d")
  if not gra_p.exists():
    return res

  cand_order = [
      f"gameresalternative{c}".lower()
      for c in dict.fromkeys([
          f"1{hid_num:03d}{ui_num:02d}",
          f"1{hid_num:02d}{ui_num}",
          f"1{hid_num}{ui_num}",
          f"2{hid_num:03d}{ui_num:02d}",
          f"2{hid_num % 100:02d}{ui_num}",
          f"{hid_num}{ui_num}",
      ])
  ]
  cand_set = set(cand_order)

  try:
    env = _load_env_bytes(gra_p)
    found_map = {}
    for o in env.objects:
      if o.type.name != "TextAsset":
        continue
      td = o.read()
      nm = str(getattr(td, "m_Name", ""))
      nml = nm.lower()
      if nml in cand_set and nml not in found_map:
        val = getattr(td, "m_Script", b"")
        bs = val.encode("utf-8", errors="surrogateescape") if isinstance(val, str) else bytes(val or b"")
        found_map[nml] = (nm, bs)
        if nml == cand_order[0]:
          break
    picked_name = None
    picked_bytes = None
    for want in cand_order:
      if want in found_map:
        picked_name, picked_bytes = found_map[want]
        break
    if not picked_bytes:
      return res

    res["table"] = picked_name
    for s1, _sid, s2 in _parse_gra_table(picked_bytes):
      if not s1 or not s2 or s1 == s2:
        continue
      if "/" in s1 and "/" in s2 and s1.lower().startswith("atlas_"):
        a1, sp1 = s1.split("/", 1)
        a2, sp2 = s2.split("/", 1)
        res["icons"].append((a1, sp1, a2, sp2))
      elif s1.startswith(("Play_", "Stop_", "Pause_", "Resume_", "Set_")) or s2.startswith(("Play_", "Stop_", "Pause_", "Resume_", "Set_")):
        res["events"][_fnv1_32(s2)] = _fnv1_32(s1)
        res["event_names"].append((s1, s2))
      elif "/" not in s1 and "/" not in s2:
        res["effects"][s1] = s2
  except Exception:
    pass
  return res


def _read_bnk_meta(bnk_path):
  bid = None
  lang_id = None
  evs = []
  if not bnk_path or not Path(bnk_path).exists():
    return bid, lang_id, evs
  try:
    b = Path(bnk_path).read_bytes()
    if len(b) >= 16 and b[:4] == b"BKHD":
      bkhd_sz = struct.unpack_from("<I", b, 4)[0]
      bid = struct.unpack_from("<I", b, 12)[0]
      if bkhd_sz >= 12 and len(b) >= 20:
        lang_id = struct.unpack_from("<I", b, 16)[0]
    pos, n = 0, len(b)
    while pos + 8 <= n:
      cid, csz = struct.unpack_from("<4sI", b, pos)
      pos += 8
      if cid == b"HIRC" and pos + 4 <= n:
        end = min(n, pos + csz)
        cnt = struct.unpack_from("<I", b, pos)[0]
        p2 = pos + 4
        for _ in range(cnt):
          if p2 + 9 > end:
            break
          ot = b[p2]
          ol = struct.unpack_from("<I", b, p2 + 1)[0]
          if ot == 4 and ol >= 4:
            evs.append(struct.unpack_from("<I", b, p2 + 5)[0])
          p2 += 5 + ol
        break
      pos += csz
  except Exception:
    pass
  return bid, lang_id, evs


_VO_SUFFIX_GROUPS = [
    ("move", ["move"]),
    ("move_atk", ["move_atk", "moveatk"]),
    ("atk", ["atk", "atkshort", "atk_short"]),
    ("atkshort", ["atkshort", "atk_short", "atk"]),
    ("atk_short", ["atk_short", "atkshort", "atk"]),
    ("atklong", ["atklong", "atk_long", "skill01", "skill1"]),
    ("atk_long", ["atk_long", "atklong", "skill01", "skill1"]),
    ("skill1", ["skill1", "skill01", "skill01_01", "atklong", "atk_long"]),
    ("skill01", ["skill01", "skill1", "skill01_01", "atklong", "atk_long"]),
    ("skill01_01", ["skill01_01", "skill01", "skill1"]),
    ("skill2", ["skill2", "skill02", "skill02_01"]),
    ("skill02", ["skill02", "skill2", "skill02_01"]),
    ("skill02_01", ["skill02_01", "skill02", "skill2"]),
    ("skill3", ["skill3", "skill03", "skill03_01", "ult"]),
    ("skill03", ["skill03", "skill3", "skill03_01", "ult"]),
    ("skill4", ["skill4", "skill04", "ult"]),
    ("skill04", ["skill04", "skill4", "ult"]),
    ("ult", ["ult", "skill03", "skill3", "skill04"]),
    ("dead", ["dead", "death"]),
    ("backhome", ["backhome", "recall"]),
    ("buyequip", ["buyequip"]),
    ("enterscene", ["enterscene", "born", "show"]),
    ("generickill", ["generickill", "kill"]),
    ("firstblood", ["firstblood"]),
    ("killlord", ["killlord"]),
    ("killturtle", ["killturtle"]),
    ("taunt", ["taunt"]),
    ("respawn", ["respawn"]),
    ("passive", ["passive", "beidong"]),
]


def patch_bnk_audio(src_bnk, dst_bnk, event_id_map=None, orig_bnk=None):
  """Salin Wwise .bnk, jaga BKHD dwSoundBankID & dwLanguageID asli (termasuk _m_id),
  dan remap Event ID HIRC dari GameResAlternative + fallback terverifikasi VO/show."""
  dst_bnk.parent.mkdir(parents=True, exist_ok=True)
  data = bytearray(Path(src_bnk).read_bytes())
  orig_bid, orig_lang, orig_evs = _read_bnk_meta(orig_bnk)
  _, _, src_evs = _read_bnk_meta(src_bnk)

  if len(data) >= 16 and data[:4] == b"BKHD":
    bkhd_sz = struct.unpack_from("<I", data, 4)[0]
    if orig_bid is not None:
      target_bid = orig_bid
    else:
      stem = Path(dst_bnk).name.split(".", 1)[0]
      base_stem = re.sub(r"_m_[a-z]{2}(?:_[a-z]+)?$", "", stem, flags=re.I)
      target_bid = _fnv1_32(base_stem)
    struct.pack_into("<I", data, 12, target_bid)
    if orig_lang is not None and bkhd_sz >= 12 and len(data) >= 20:
      struct.pack_into("<I", data, 16, orig_lang)

  ev_map = dict(event_id_map or {})
  dst_low = Path(dst_bnk).name.lower()

  # Fallback remap untuk bank show_* / show_vo_* (lobi)
  if orig_evs and src_evs and dst_low.startswith("show_"):
    if len(orig_evs) == 1 and not any(se in ev_map or se == orig_evs[0] for se in src_evs):
      ev_map[src_evs[0]] = orig_evs[0]

  # Fallback remap terverifikasi untuk event vo_* yang belum tercantum di GameResAlternative
  if orig_evs and src_evs and dst_low.startswith("vo_"):
    m_src = re.match(r"^vo_(\d+)", Path(src_bnk).name, re.I)
    m_def = re.match(r"^vo_(\d+)", Path(dst_bnk).name, re.I)
    if m_src and m_def:
      sid, did = m_src.group(1), m_def.group(1)
      orig_set = set(orig_evs)
      src_set = set(src_evs)
      already_dst = set(ev_map.values()) | (orig_set & src_set)
      already_src = set(ev_map.keys())
      for d_suf, s_cands in _VO_SUFFIX_GROUPS:
        h_def = _fnv1_32(f"Play_vo_{did}_{d_suf}")
        if h_def not in orig_set or h_def in already_dst:
          continue
        for s_suf in s_cands:
          h_src = _fnv1_32(f"Play_vo_{sid}_{s_suf}")
          if h_src in src_set and h_src not in already_src:
            ev_map[h_src] = h_def
            already_dst.add(h_def)
            already_src.add(h_src)
            break

  ev_patched = 0
  if ev_map:
    pos = 0
    n = len(data)
    while pos + 8 <= n:
      cid = bytes(data[pos : pos + 4])
      csz = struct.unpack_from("<I", data, pos + 4)[0]
      pos += 8
      if cid == b"HIRC" and pos + 4 <= n:
        end = min(n, pos + csz)
        cnt = struct.unpack_from("<I", data, pos)[0]
        p2 = pos + 4
        for _ in range(cnt):
          if p2 + 9 > end:
            break
          otype = data[p2]
          olen = struct.unpack_from("<I", data, p2 + 1)[0]
          if otype == 4 and olen >= 4:
            oid = struct.unpack_from("<I", data, p2 + 5)[0]
            new_oid = ev_map.get(oid)
            if new_oid is not None and new_oid != oid:
              struct.pack_into("<I", data, p2 + 5, new_oid)
              ev_patched += 1
          p2 += 5 + olen
        break
      pos += csz

  Path(dst_bnk).write_bytes(data)
  return ev_patched


def patch_bundle_to_default(src_file, orig_def_file, dst_file, target_sk, ext_cab_map=None, used_cabs=None):
  dst_file.parent.mkdir(parents=True, exist_ok=True)
  if UnityPy is None:
    shutil.copy2(src_file, dst_file)
    return True

  if used_cabs is None:
    used_cabs = set()

  orig_info = inspect_bundle(orig_def_file) if (orig_def_file and Path(orig_def_file).exists()) else None
  env = _load_env_bytes(src_file)

  cabs = [k for k in env.file.files.keys() if k.startswith("CAB-") and "." not in k]
  src_cab = cabs[0] if cabs else None
  new_cab = _make_unique_cab(orig_info["cab"] if orig_info else None, src_cab, used_cabs)

  local_cab_map = dict(ext_cab_map or {})
  if src_cab and new_cab:
    local_cab_map[src_cab] = new_cab

  orig_keys = orig_info["containers"] if orig_info else []
  orig_main = _pick_main_key(orig_keys)
  orig_uses_skin_word = any(isinstance(k, str) and "_skin" in k.lower() for k in orig_keys)
  objs_by_pid = {o.path_id: o for o in env.objects}

  for obj in env.objects:
    if obj.type.name == "AssetBundle":
      try:
        tree = obj.read_typetree()
        if orig_info and orig_info["ab_name"]:
          tree["m_Name"] = orig_info["ab_name"]
        if orig_info and orig_info["ab_bundle_name"] is not None:
          tree["m_AssetBundleName"] = orig_info["ab_bundle_name"]

        pairs, was_dict = _iter_container_pairs(tree.get("m_Container"))
        src_keys = [k for k, _ in pairs if isinstance(k, str)]
        src_main = _pick_main_key(src_keys)
        new_pairs = []

        for k, v in pairs:
          nk = k
          if isinstance(k, str):
            if orig_main and src_main and k == src_main:
              nk = orig_main
              fid, pid = _extract_pptr(v)
              if fid == 0 and pid and pid in objs_by_pid:
                _sync_prefab_names(objs_by_pid[pid], orig_info, orig_main, objs_by_pid, target_sk)
            elif target_sk and target_sk.lower() in k.lower():
              repl = "_skin" if orig_uses_skin_word else ""
              nk = re.sub(rf"_{re.escape(target_sk)}(_add)?", repl, k, flags=re.I)
          new_pairs.append([nk, v] if not was_dict else (nk, v))

        tree["m_Container"] = dict(new_pairs) if was_dict else new_pairs
        obj.save_typetree(tree)
      except Exception:
        ab = obj.read()
        if orig_info and orig_info["ab_name"] and hasattr(ab, "m_Name"):
          ab.m_Name = orig_info["ab_name"]
        if orig_info and orig_info["ab_bundle_name"] and hasattr(ab, "m_AssetBundleName"):
          ab.m_AssetBundleName = orig_info["ab_bundle_name"]
        pairs, was_dict = _iter_container_pairs(getattr(ab, "m_Container", []))
        src_keys = [k for k, _ in pairs if isinstance(k, str)]
        src_main = _pick_main_key(src_keys)
        new_pairs = []
        for k, v in pairs:
          nk = k
          if isinstance(k, str):
            if orig_main and src_main and k == src_main:
              nk = orig_main
              fid, pid = _extract_pptr(v)
              if fid == 0 and pid and pid in objs_by_pid:
                _sync_prefab_names(objs_by_pid[pid], orig_info, orig_main, objs_by_pid, target_sk)
            elif target_sk and target_sk.lower() in k.lower():
              repl = "_skin" if orig_uses_skin_word else ""
              nk = re.sub(rf"_{re.escape(target_sk)}(_add)?", repl, k, flags=re.I)
          new_pairs.append((nk, v))
        if new_pairs:
          ab.m_Container = dict(new_pairs) if was_dict else new_pairs
        ab.save()
      break

  if orig_def_file and Path(orig_def_file).exists():
    try:
      orig_env = _load_env_bytes(orig_def_file)
      orig_mstr = None
      orig_s1 = orig_s2 = None
      for o_mb in orig_env.objects:
        if o_mb.type.name == "MonoBehaviour":
          try:
            ot = o_mb.read_typetree()
          except Exception:
            continue
          if isinstance(ot, dict) and "m_strName" in ot and "FilterInfo" in ot:
            orig_mstr = ot.get("m_strName") or None
            fi = ot.get("FilterInfo") or {}
            orig_s1 = fi.get("strSpliteNode1") or None
            orig_s2 = fi.get("strSpliteNode2") or None
            break
      if orig_mstr or orig_s1 or orig_s2:
        for s_mb in env.objects:
          if s_mb.type.name == "MonoBehaviour":
            try:
              st = s_mb.read_typetree()
            except Exception:
              continue
            if isinstance(st, dict) and "m_strName" in st and "FilterInfo" in st:
              changed_mb = False
              if orig_mstr and st.get("m_strName") != orig_mstr:
                st["m_strName"] = orig_mstr
                changed_mb = True
              fi = st.get("FilterInfo")
              if isinstance(fi, dict):
                if orig_s1 and fi.get("strSpliteNode1"):
                  fi["strSpliteNode1"] = orig_s1
                  changed_mb = True
                if orig_s2 and fi.get("strSpliteNode2"):
                  fi["strSpliteNode2"] = orig_s2
                  changed_mb = True
              if changed_mb:
                s_mb.save_typetree(st)
              break
    except Exception:
      pass

  _apply_cab_and_save(env, local_cab_map, dst_file)
  return True


def patch_ui_bundle(src_file, orig_def_file, dst_file, src_id_str, def_id_str, used_cabs=None):
  dst_file.parent.mkdir(parents=True, exist_ok=True)
  if UnityPy is None:
    shutil.copy2(src_file, dst_file)
    return True

  if used_cabs is None:
    used_cabs = set()

  orig_info = inspect_bundle(orig_def_file) if (orig_def_file and Path(orig_def_file).exists()) else None
  env = _load_env_bytes(src_file)

  cabs = [k for k in env.file.files.keys() if k.startswith("CAB-") and "." not in k]
  src_cab = cabs[0] if cabs else None
  new_cab = _make_unique_cab(orig_info["cab"] if orig_info else None, src_cab, used_cabs)
  local_cab_map = {src_cab: new_cab} if (src_cab and new_cab) else {}

  id_pat = re.compile(rf"(?<!\d){re.escape(src_id_str)}(?!\d)", re.I)

  orig_keys = orig_info["containers"] if orig_info else []
  orig_by_ext = {}
  for ok in orig_keys:
    ext = Path(ok).suffix.lower()
    orig_by_ext.setdefault(ext, []).append(ok)

  objs_by_pid = {o.path_id: o for o in env.objects}

  for obj in env.objects:
    if obj.type.name == "AssetBundle":
      try:
        tree = obj.read_typetree()
        if orig_info and orig_info["ab_name"]:
          tree["m_Name"] = orig_info["ab_name"]
        if orig_info and orig_info["ab_bundle_name"] is not None:
          tree["m_AssetBundleName"] = orig_info["ab_bundle_name"]

        pairs, was_dict = _iter_container_pairs(tree.get("m_Container"))
        ext_used = {}
        new_pairs = []
        for k, v in pairs:
          nk = k
          if isinstance(k, str):
            if id_pat.search(k):
              nk = id_pat.sub(def_id_str, k)
            else:
              ext = Path(k).suffix.lower()
              idx_e = ext_used.get(ext, 0)
              if ext in orig_by_ext and idx_e < len(orig_by_ext[ext]):
                nk = orig_by_ext[ext][idx_e]
                ext_used[ext] = idx_e + 1
            fid, pid = _extract_pptr(v)
            if fid == 0 and pid and pid in objs_by_pid:
              t_obj = objs_by_pid[pid]
              target_rn = orig_info["root_names"].get(nk) if orig_info else None
              if target_rn:
                _rename_obj_safe(t_obj, target_rn)
              else:
                try:
                  td = t_obj.read()
                  nm = getattr(td, "m_Name", "")
                  if nm and id_pat.search(nm):
                    _rename_obj_safe(t_obj, id_pat.sub(def_id_str, nm))
                except Exception:
                  pass
          new_pairs.append([nk, v] if not was_dict else (nk, v))

        tree["m_Container"] = dict(new_pairs) if was_dict else new_pairs
        obj.save_typetree(tree)
      except Exception:
        pass
      break

  for obj in env.objects:
    if obj.type.name in ("Sprite", "Texture2D", "Material", "GameObject", "MonoBehaviour"):
      try:
        td = obj.read()
        nm = getattr(td, "m_Name", "")
        if nm and id_pat.search(nm):
          _rename_obj_safe(obj, id_pat.sub(def_id_str, nm))
      except Exception:
        pass

  _apply_cab_and_save(env, local_cab_map, dst_file)
  return True


def _load_atlas_parts(env):
  sprites = {}
  for o in env.objects:
    if o.type.name == "MonoBehaviour":
      try:
        t = o.read_typetree()
      except Exception:
        continue
      sps = t.get("mSprites")
      if isinstance(sps, list) and sps:
        for sp in sps:
          if isinstance(sp, dict) and sp.get("name"):
            sprites[str(sp["name"])] = sp
        break

  texs = [o for o in env.objects if o.type.name == "Texture2D"]
  main_obj = mask_obj = None
  for o in texs:
    try:
      nm = (getattr(o.read(), "m_Name", "") or "").lower()
    except Exception:
      nm = ""
    if nm.endswith("_main"):
      main_obj = o
    elif nm.endswith("_mask"):
      mask_obj = o
  if main_obj is None:
    best_area = -1
    for o in texs:
      if o is mask_obj:
        continue
      try:
        td = o.read()
        area = int(getattr(td, "m_Width", 0)) * int(getattr(td, "m_Height", 0))
        if area > best_area:
          best_area = area
          main_obj = o
      except Exception:
        pass
  if not sprites or main_obj is None:
    return None
  main_td = main_obj.read()
  main_img = main_td.image
  mask_td = mask_obj.read() if mask_obj is not None else None
  mask_img = mask_td.image if mask_td is not None else None
  return sprites, main_td, main_img, mask_td, mask_img


def _save_tex_rgba32(tex_td, img):
  rgba = img.convert("RGBA")
  if TextureFormat is not None:
    tex_td.set_image(rgba, target_format=TextureFormat.RGBA32)
  else:
    tex_td.image = rgba
  sd = getattr(tex_td, "m_StreamData", None)
  if sd is not None:
    if hasattr(sd, "offset"):
      sd.offset = 0
    if hasattr(sd, "size"):
      sd.size = 0
    if hasattr(sd, "path"):
      sd.path = ""
  tex_td.save()


def _get_skill_atlas_index(assets_root, ui_rel):
  ud = assets_root / ui_rel
  if not ud.exists() or UnityPy is None:
    return {"def": {}, "skin": {}}

  def_files = sorted(f for f in ud.glob("Atlas_SkillIcon*.unity3d") if f.is_file())
  skin_files = sorted(f for f in ud.glob("Atlas_SkinSkill*.unity3d") if f.is_file())
  latest_mt = 0
  for f in def_files + skin_files:
    try:
      mt = int(f.stat().st_mtime)
      if mt > latest_mt:
        latest_mt = mt
    except OSError:
      pass
  sig = f"{ui_rel}:{len(def_files)}:{len(skin_files)}:{latest_mt}"
  cache_p = Path("/sdcard/Download/.mlgen_skill_atlas_cache.json")

  if cache_p.exists():
    try:
      raw = json.loads(cache_p.read_text(encoding="utf-8"))
      if isinstance(raw, dict) and raw.get("sig") == sig:
        return raw
    except Exception:
      pass

  def _extract_names(path_obj):
    try:
      env = _load_env_bytes(path_obj)
      for o in env.objects:
        if o.type.name == "MonoBehaviour":
          t = o.read_typetree()
          sps = t.get("mSprites")
          if isinstance(sps, list) and sps:
            return [str(sp["name"]) for sp in sps if isinstance(sp, dict) and sp.get("name")]
          break
    except Exception:
      pass
    return []

  idx = {"sig": sig, "def": {}, "skin": {}}
  for f in def_files:
    clean_p = get_clean_source(assets_root, f"{ui_rel}/{f.name}")
    nms = _extract_names(clean_p)
    if nms:
      idx["def"][f.name] = nms
  for f in skin_files:
    nms = _extract_names(f)
    if nms:
      idx["skin"][f.name] = nms

  try:
    cache_p.write_text(json.dumps(idx), encoding="utf-8")
  except Exception:
    pass
  return idx


def _paste_icon_pairs(assets_root, ui_rel, pack_dir, pair_list):
  """Tempel daftar (def_atlas_fname, def_sprite, src_atlas_fname, src_sprite) ke atlas default."""
  ud = assets_root / ui_rel
  if not ud.exists() or not pair_list:
    return 0

  by_def_atlas = {}
  for d_fn, d_sp, s_fn, s_sp in pair_list:
    if not d_fn.endswith(".unity3d"):
      d_fn += ".unity3d"
    if not s_fn.endswith(".unity3d"):
      s_fn += ".unity3d"
    if (ud / d_fn).exists() and (ud / s_fn).exists():
      by_def_atlas.setdefault(d_fn, []).append((d_sp, s_fn, s_sp))
  if not by_def_atlas:
    return 0

  src_cache = {}
  def _get_src(fname):
    if fname not in src_cache:
      env = _load_env_bytes(ud / fname)
      parts = _load_atlas_parts(env)
      if not parts:
        src_cache[fname] = None
      else:
        sps, _, s_main, _, s_mask = parts
        s_rgba = s_main.convert("RGBA")
        if s_mask is not None:
          sm_rgb = s_mask.convert("L")
          sm_a = s_mask.convert("RGBA").split()[3]
          s_alpha = sm_a if (sm_rgb.getextrema()[1] == 0 and sm_a.getextrema()[0] < 255) else sm_rgb
        else:
          s_alpha = s_rgba.split()[3]
        src_cache[fname] = (sps, s_rgba, s_alpha)
    return src_cache[fname]

  total_pasted = 0
  resample = getattr(Image, "Resampling", Image).LANCZOS

  for def_fname, jobs in by_def_atlas.items():
    def_rel = f"{ui_rel}/{def_fname}"
    def_env = _load_env_bytes(get_clean_source(assets_root, def_rel))
    d_parts = _load_atlas_parts(def_env)
    if not d_parts:
      continue

    d_sps, d_main_td, d_main_img, d_mask_td, d_mask_img = d_parts
    d_main_rgba = d_main_img.convert("RGBA")
    d_mask_rgba = d_mask_img.convert("RGBA") if d_mask_img is not None else None
    dw_img, dh_img = d_main_rgba.size
    pasted = 0

    for d_sp_name, src_fname, s_sp_name in jobs:
      sp_d = d_sps.get(d_sp_name)
      if not sp_d:
        continue
      src_pack = _get_src(src_fname)
      if not src_pack:
        continue
      s_sps, s_rgba, s_alpha = src_pack
      sp_s = s_sps.get(s_sp_name)
      if not sp_s:
        continue

      sw_img, sh_img = s_rgba.size
      sx, sy = max(0, int(sp_s.get("x", 0))), max(0, int(sp_s.get("y", 0)))
      sw, sh = int(sp_s.get("width", 0)), int(sp_s.get("height", 0))
      dx, dy = max(0, int(sp_d.get("x", 0))), max(0, int(sp_d.get("y", 0)))
      dw, dh = int(sp_d.get("width", 0)), int(sp_d.get("height", 0))
      if sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        continue
      if sx + sw > sw_img or sy + sh > sh_img or dx + dw > dw_img or dy + dh > dh_img:
        continue

      crop_rgb = s_rgba.crop((sx, sy, sx + sw, sy + sh))
      crop_a = s_alpha.crop((sx, sy, sx + sw, sy + sh))
      if (sw, sh) != (dw, dh):
        crop_rgb = crop_rgb.resize((dw, dh), resample)
        crop_a = crop_a.resize((dw, dh), resample)

      r, g, b, _ = crop_rgb.split()
      if d_mask_rgba is not None:
        d_main_rgba.paste(Image.merge("RGBA", (r, g, b, Image.new("L", (dw, dh), 255))), (dx, dy))
        d_mask_rgba.paste(Image.merge("RGBA", (crop_a, crop_a, crop_a, crop_a)), (dx, dy))
      else:
        d_main_rgba.paste(Image.merge("RGBA", (r, g, b, crop_a)), (dx, dy))
      pasted += 1

    if pasted > 0:
      _save_tex_rgba32(d_main_td, d_main_rgba)
      if d_mask_td is not None and d_mask_rgba is not None:
        _save_tex_rgba32(d_mask_td, d_mask_rgba)
      out_bytes = _save_env_original(def_env)
      chk = UnityPy.load(out_bytes)
      if any(o.type.name == "AssetBundle" for o in chk.objects):
        dst_p = pack_dir / def_rel
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        dst_p.write_bytes(out_bytes)
        total_pasted += pasted

  return total_pasted


def patch_skin_skill_icons(assets_root, ui_rel, pack_dir, hid_num, target_sk, gra_icons=None):
  """Universal untuk semua hero & skin: prioritaskan peta resmi GameResAlternative,
  lalu fallback ke pemindai universal Atlas_SkinSkill* -> Atlas_SkillIcon*."""
  if UnityPy is None or Image is None or hid_num <= 0:
    return 0
  if gra_icons:
    n_gra = _paste_icon_pairs(assets_root, ui_rel, pack_dir, gra_icons)
    if n_gra > 0:
      return n_gra

  ud = assets_root / ui_rel
  if not ud.exists():
    return 0
  sk_digits = re.sub(r"\D", "", str(target_sk))
  if not sk_digits:
    return 0
  sk_num = int(sk_digits)
  ui_num = sk_num + 1

  idx = _get_skill_atlas_index(assets_root, ui_rel)
  def_pat = re.compile(rf"^S0?{hid_num}(\d{{2,3}})$", re.I)
  tgt_pats = [
      re.compile(rf"^S0?{hid_num}(\d{{2,3}})_skin0?{sk_num}$", re.I),
      re.compile(rf"^S0?{hid_num}(\d{{2,3}})_skin0?{sk_num}_.*$", re.I),
      re.compile(rf"^S0?{hid_num}(\d{{2,3}})_{ui_num:02d}$", re.I),
  ]

  skin_slots = {}
  for fname, nms in idx.get("skin", {}).items():
    for nm in nms:
      for pat in tgt_pats:
        m = pat.match(nm)
        if m:
          skin_slots.setdefault(m.group(1), (fname, nm))
          break
  if not skin_slots:
    return 0

  pairs = []
  for fname, nms in idx.get("def", {}).items():
    for nm in nms:
      m = def_pat.match(nm)
      if m and m.group(1) in skin_slots:
        s_fn, s_nm = skin_slots[m.group(1)]
        pairs.append((fname, nm, s_fn, s_nm))
  return _paste_icon_pairs(assets_root, ui_rel, pack_dir, pairs)


def _build_effect_regex(base_codes, hname):
  toks = set(base_codes)
  clean_h = re.sub(r"[^a-z0-9]", "", hname.lower())
  if len(clean_h) >= 3:
    toks.add(clean_h)
  extra_fx = {
      "cowboy": ["newcowboy"],
      "alucard": ["war2alucard"],
      "facinan": ["gusion"],
      "lee": ["newlee"],
      "mike": ["granger"],
      "beilanita": ["benedetta"],
      "benedetta": ["beilanita"],
      "kaijiacike": ["suyou", "kaijiashoubi"],
  }
  for bc in list(toks):
    for ex in extra_fx.get(bc, []):
      toks.add(ex)
  escaped = "|".join(sorted((re.escape(t) for t in toks if len(t) >= 3), key=len, reverse=True))
  return re.compile(rf"^(?:zzp[12]_)?(?:nextnext_|next_|new|war2)?(?:{escaped})_", re.I)


def _find_ui_bundle_pair(ud, prefix, hid_num, ui_num):
  def_cands = [
      (f"{hid_num}1", f"{prefix}{hid_num}1_add.unity3d"),
      (f"{hid_num:02d}1", f"{prefix}{hid_num:02d}1_add.unity3d"),
      (f"{hid_num:03d}1", f"{prefix}{hid_num:03d}1_add.unity3d"),
  ]
  def_tag, def_file = None, None
  for tag, fn in def_cands:
    p = ud / fn
    if p.exists():
      def_tag, def_file = tag, p
      break
  if def_file is None:
    return None, None, None, None

  src_cands = [
      (f"{hid_num}{ui_num}", f"{prefix}{hid_num}{ui_num}_add.unity3d"),
      (f"{hid_num:02d}{ui_num}", f"{prefix}{hid_num:02d}{ui_num}_add.unity3d"),
      (f"{hid_num}{ui_num:02d}", f"{prefix}{hid_num}{ui_num:02d}_add.unity3d"),
      (f"{hid_num:03d}{ui_num}", f"{prefix}{hid_num:03d}{ui_num}_add.unity3d"),
      (f"1{hid_num:03d}{ui_num:02d}", f"{prefix}1{hid_num:03d}{ui_num:02d}_add.unity3d"),
  ]
  if ui_num == 10:
    src_cands.append((f"{hid_num}0", f"{prefix}{hid_num}0_add.unity3d"))
    src_cands.append((f"{hid_num:02d}0", f"{prefix}{hid_num:02d}0_add.unity3d"))

  for tag, fn in src_cands:
    p = ud / fn
    if p.exists():
      return tag, p, def_tag, def_file
  return None, None, def_tag, def_file


def _find_audio_banks(aud_dir, hid_num, ui_num):
  def4 = f"1{hid_num:02d}1" if hid_num < 100 else f"2{hid_num % 100:02d}1"
  def6 = f"1{hid_num:03d}01"
  has_def4 = any(
      aud_dir.glob(f"{p}_{def4}.*.bnk")
      for p in ("sfx", "vo", "show", "show_vo")
  ) or any(
      (aud_dir / f"{p}_{def4}.2021.bnk").exists()
      for p in ("sfx", "vo", "show", "show_vo")
  )
  use_def = def4 if has_def4 else def6

  cand_pairs = [
      (f"1{hid_num:03d}{ui_num:02d}", use_def),
      (f"1{hid_num:03d}{ui_num}", use_def),
      (f"2{hid_num:03d}{ui_num:02d}", f"2{hid_num:03d}01"),
  ]
  if hid_num < 100:
    cand_pairs.append((f"1{hid_num:02d}{ui_num}", use_def))
  else:
    cand_pairs.append((f"2{hid_num % 100:02d}{ui_num}", use_def))
    cand_pairs.append((f"1{hid_num}{ui_num}", use_def))

  results = []
  seen = set()
  for tgt_bid, def_bid in cand_pairs:
    matches = sorted(set(
        list(aud_dir.glob(f"*_{tgt_bid}.*.bnk"))
        + list(aud_dir.glob(f"*_{tgt_bid}_*.bnk"))
        + list(aud_dir.glob(f"*_{tgt_bid}.bnk"))
    ))
    for af in matches:
      if af.name in seen:
        continue
      seen.add(af.name)
      mapped = af.name.replace(f"_{tgt_bid}", f"_{def_bid}", 1)
      if not (aud_dir / mapped).exists():
        m_ani = re.match(rf"^([A-Za-z0-9]+)_{re.escape(tgt_bid)}_(\d+)(\..*\.bnk)$", af.name)
        if m_ani:
          def_matches = list(aud_dir.glob(f"{m_ani.group(1)}_{def_bid}_*{m_ani.group(3)}"))
          if def_matches:
            mapped = def_matches[0].name
      results.append((af, mapped))

  # Fallback universal: jika default punya varian bahasa lokal (_m_id, _m_ja, dll.)
  # tapi skin target tidak punya dubbing bahasa itu, arahkan suara dasar skin ke slot lokal tsb.
  mapped_low = {m.lower() for _, m in results}
  for pref in ("vo", "show_vo"):
    base_src = None
    any_lang_src = None
    for af, mapped in results:
      ml = mapped.lower()
      if ml.startswith(f"{pref}_{use_def}."):
        base_src = af
        break
      if any_lang_src is None and ml.startswith(f"{pref}_{use_def}_m_"):
        any_lang_src = af
    chosen_src = base_src or any_lang_src
    if chosen_src is None:
      continue
    for loc_def in sorted(aud_dir.glob(f"{pref}_{use_def}_m_*.bnk")):
      if loc_def.name.lower() not in mapped_low:
        results.append((chosen_src, loc_def.name))
        mapped_low.add(loc_def.name.lower())

  return results


def _resolve_skin_display_name(code, hname, s, sk_num, sdb, get_wb, get_lbl):
  c_low = code.lower()
  h_low = hname.lower()
  if c_low in VERIFIED_SKIN_SLOTS and s in VERIFIED_SKIN_SLOTS[c_low]:
    return VERIFIED_SKIN_SLOTS[c_low][s]
  if h_low in VERIFIED_SKIN_SLOTS and s in VERIFIED_SKIN_SLOTS[h_low]:
    return VERIFIED_SKIN_SLOTS[h_low][s]

  sname = (get_wb(code, s, sk_num) if callable(get_wb) else None) or (get_lbl(code, s) if callable(get_lbl) else f"Skin {sk_num:02d}")
  smeta = sdb.get((code, s), {})
  if sname.lower().startswith("skin ") and smeta.get("name"):
    sname = smeta["name"]
  return sname


def run_hero_diagnostic(chosen, ui):
  clr, banner = ui["clr"], ui["banner"]
  C_BOLD, C_CYAN, C_YELLOW = ui["C_BOLD"], ui["C_CYAN"], ui["C_YELLOW"]
  C_WHITE, C_GREEN, C_RED, C_DIM = ui["C_WHITE"], ui["C_GREEN"], ui["C_RED"], ui["C_DIM"]

  assets_root = resolve_assets_root()
  code = chosen["code"]
  hname = chosen["disp"]
  hid = int(chosen.get("hid") or 0)
  base_codes = list(dict.fromkeys([code.lower()] + [c.lower() for c in chosen.get("codes", [])]))
  fx_re = _build_effect_regex(base_codes, hname)

  banner()
  print()
  print("  " + clr(f"DIAGNOSA: {hname.upper()} (HID={hid}, codes={base_codes})", C_BOLD + C_CYAN))
  print("  " + clr(f"Folder  : {assets_root}", C_DIM + C_WHITE))
  print(clr("  " + "─" * 42, C_DIM + C_CYAN))

  h_dir = assets_root / "Art/android/h"
  h_files = sorted(f.name for bc in base_codes for f in h_dir.glob(f"hero_{bc}_*")) if h_dir.exists() else []
  print("  " + clr(f"[Model h/]      {len(h_files)} file", C_GREEN if h_files else C_RED))

  fx_cnt = 0
  fx_dirs = set()
  art_dir = assets_root / "Art/android"
  if art_dir.exists():
    for sub in art_dir.iterdir():
      if sub.is_dir() and (len(sub.name) == 1 or sub.name.startswith(("zzp1_", "zzp2_"))) and sub.name != "h":
        for f in sub.iterdir():
          if f.is_file() and fx_re.match(f.name):
            fx_cnt += 1
            fx_dirs.add(sub.name)
  print("  " + clr(f"[Efek a-z/zzp]  {fx_cnt} file di: {sorted(fx_dirs)}", C_GREEN if fx_cnt else C_RED))

  for u_sub in ("UI/android", "AstcInPack/UI/android"):
    ud = assets_root / u_sub
    if ud.exists() and hid:
      u1 = sorted(f.name for f in ud.glob(f"Hero{hid}*_add.unity3d"))
      u2 = sorted(f.name for f in ud.glob(f"Atlas_HQHeroAtlas{hid}*_add.unity3d"))
      print("  " + clr(f"[{u_sub}] Hero:{len(u1)} | HQAtlas:{len(u2)}", C_GREEN if (u1 or u2) else C_YELLOW))

  aud_dir = assets_root / "Audio/android"
  if aud_dir.exists() and hid:
    p6 = f"1{hid:03d}"
    a_files = sorted(f.name for f in aud_dir.glob(f"*_{p6}*"))
    print("  " + clr(f"[Audio {p6}*] {len(a_files)} file: {a_files[:4]}", C_GREEN if a_files else C_YELLOW))

  def_h = get_clean_source(assets_root, f"Art/android/h/hero_{code}_skin.unity3d")
  if def_h.exists():
    inf = inspect_bundle(def_h)
    print("  " + clr(f"[Default CAB]   {inf['cab']}", C_CYAN))
    print("  " + clr(f"[Containers]    {inf['containers'][:2]}", C_CYAN))
    print("  " + clr(f"[Externals]     {inf['exts'][:4]}", C_CYAN))

  print()
  input("  Tekan Enter untuk kembali...")


def run_skin_builder(chosen, sdb, ui):
  clr = ui["clr"]
  box_line = ui["box_line"]
  banner = ui["banner"]
  get_wb = ui["get_wb"]
  get_lbl = ui["get_lbl"]
  C_BOLD, C_CYAN, C_YELLOW = ui["C_BOLD"], ui["C_CYAN"], ui["C_YELLOW"]
  C_WHITE, C_GREEN, C_RED = ui["C_WHITE"], ui["C_GREEN"], ui["C_RED"]
  C_MAGENTA, C_DIM = ui["C_MAGENTA"], ui["C_DIM"]

  assets_root = resolve_assets_root()
  out_dir = Path("/sdcard/Download")
  code = chosen["code"]
  hname = chosen["disp"]
  hid_num = int(chosen.get("hid") or 0)
  skins = [s for s in chosen["skins"] if s != "default"]

  banner()
  print()
  hdr_left = hname.upper()
  hdr_right = f"{len(skins)} Skin"
  gap = max(1, 42 - len(hdr_left) - len(hdr_right))
  print("  " + clr(hdr_left, C_BOLD + C_CYAN) + (" " * gap) + clr(hdr_right, C_BOLD + C_YELLOW))
  print(clr("  " + "─" * 42, C_DIM + C_CYAN))

  skin_labels = []
  for i, s in enumerate(skins, 1):
    sk_num = int(re.sub(r"\D", "", s) or i)
    sname = _resolve_skin_display_name(code, hname, s, sk_num, sdb, get_wb, get_lbl)
    skin_labels.append((s, sk_num, sname))
    tag = clr(f"({s})", C_DIM + C_CYAN)
    print("  " + clr(f"{i:>3}.", C_BOLD + C_YELLOW) + " " + clr(sname, C_BOLD + C_WHITE) + " " + tag)

  print(clr("  " + "─" * 42, C_DIM + C_CYAN))
  print(clr("  [0] Kembali ke Daftar Hero", C_MAGENTA))
  sel = input("  Pilih nomor skin: ").strip()
  if not sel.isdigit() or not (1 <= int(sel) <= len(skin_labels)):
    return

  target_sk, sk_num_int, target_sname = skin_labels[int(sel) - 1]
  ui_target_num = sk_num_int + 1

  safe_title = re.sub(r'[\\/:*?"<>|]', "", f"{hname} - {target_sname}").strip()
  stage_root = out_dir / f".tmp_{re.sub(r'\W+', '_', safe_title)}"
  if stage_root.exists():
    shutil.rmtree(stage_root)
  pack_dir = stage_root / safe_title

  primary_code = code.lower()
  base_codes = list(dict.fromkeys([primary_code] + [c.lower() for c in chosen.get("codes", [])]))
  h_dir = assets_root / "Art/android/h"
  if h_dir.exists():
    for hf in h_dir.glob("hero_*_skin.unity3d"):
      hc = hf.name.removeprefix("hero_").removesuffix("_skin.unity3d").lower()
      if any(hc.startswith(bc) for bc in base_codes) and hc not in base_codes:
        base_codes.append(hc)

  gra = load_skin_gra_mappings(assets_root, hid_num, ui_target_num)
  fx_re = _build_effect_regex(base_codes, hname)
  global_art_cabs = _collect_global_art_cabs(assets_root)
  cnt_h = cnt_fx = cnt_zzp = cnt_ui = cnt_icon = cnt_aud = cnt_ev = er = 0
  used_cabs = set()
  ext_warnings = []

  print()
  gra_tag = f" | GRA: {gra['table']}" if gra["table"] else ""
  print(clr(f"  Memproses: {safe_title} ({target_sk} -> Default{gra_tag}) ...", C_YELLOW))

  # 1. MODEL 3D (Art/android/h/ & AstcInPack/Art/android/h/)
  for h_rel_base in ("Art/android/h", "AstcInPack/Art/android/h"):
    cur_h = assets_root / h_rel_base
    if not cur_h.exists():
      continue
    for bc in base_codes:
      bc_has_target = any(cur_h.glob(f"hero_{bc}_{target_sk}*"))
      if bc != primary_code and not bc_has_target:
        continue

      base_cands = [
          get_clean_source(assets_root, f"{h_rel_base}/hero_{bc}_{target_sk}_add.unity3d"),
          get_clean_source(assets_root, f"{h_rel_base}/hero_{bc}_{target_sk}.unity3d"),
      ]
      slot_specs = [
          ("skin", f"{h_rel_base}/hero_{bc}_skin.unity3d", base_cands),
          ("high", f"{h_rel_base}/hero_{bc}_skin_high_add.unity3d", [
              get_clean_source(assets_root, f"{h_rel_base}/hero_{bc}_{target_sk}_high_add.unity3d"),
          ] + base_cands),
          ("extlow", f"{h_rel_base}/hero_{bc}_skin_extlow_add.unity3d", [
              get_clean_source(assets_root, f"{h_rel_base}/hero_{bc}_{target_sk}_extlow_add.unity3d"),
          ] + base_cands),
          ("shadow", f"{h_rel_base}/hero_{bc}_skin_shadow_high_add.unity3d", [
              get_clean_source(assets_root, f"{h_rel_base}/hero_{bc}_{target_sk}_shadow_high_add.unity3d"),
          ]),
      ]

      resolved = []
      ext_cab_map = {}
      seen_src = set()
      known_orig_exts = set()
      for slot_name, orig_rel, cands in slot_specs:
        orig_clean = get_clean_source(assets_root, orig_rel)
        if not orig_clean.exists() and slot_name != "skin":
          continue
        src_f = next((sp for sp in cands if sp.exists()), None)
        if src_f is None:
          continue
        resolved.append((slot_name, orig_rel, orig_clean, src_f))
        if orig_clean.exists():
          oinf = inspect_bundle(orig_clean)
          known_orig_exts.update(oinf["exts"])
          if src_f not in seen_src:
            seen_src.add(src_f)
            sinf = inspect_bundle(src_f)
            if sinf["cab"] and oinf["cab"] and sinf["cab"] != oinf["cab"]:
              ext_cab_map[sinf["cab"]] = oinf["cab"]

      for slot_name, orig_rel, orig_clean, src_f in resolved:
        dst_f = pack_dir / orig_rel
        try:
          sinf = inspect_bundle(src_f)
          for ep in sinf["exts"]:
            if ep.startswith("archive:/") and ep not in known_orig_exts:
              mapped = any(sc.lower() in ep for sc in ext_cab_map)
              is_global = any(gc in ep for gc in global_art_cabs)
              if not mapped and not is_global:
                ext_warnings.append(f"{Path(orig_rel).name} -> {ep}")
          patch_bundle_to_default(
              src_f,
              orig_clean if orig_clean.exists() else None,
              dst_f,
              target_sk,
              ext_cab_map,
              used_cabs,
          )
          cnt_h += 1
        except Exception as e:
          print(clr(f"  [ERR h] {Path(orig_rel).name}: {e}", C_RED))
          er += 1

    # Lobby Showcase (heroshow_*)
    for show_f in cur_h.glob(f"heroshow_*_{target_sk}*_add.unity3d"):
      low_sh = show_f.name.lower()
      if any(bc in low_sh for bc in base_codes):
        def_sh_name = re.sub(rf"_{re.escape(target_sk)}", "_skin", show_f.name, flags=re.I)
        orig_sh = get_clean_source(assets_root, f"{h_rel_base}/{def_sh_name}")
        if not orig_sh.exists():
          alt_name = re.sub(rf"_{re.escape(target_sk)}", "", show_f.name, flags=re.I)
          alt_orig = get_clean_source(assets_root, f"{h_rel_base}/{alt_name}")
          if alt_orig.exists():
            def_sh_name, orig_sh = alt_name, alt_orig
        try:
          patch_bundle_to_default(show_f, orig_sh if orig_sh.exists() else None, pack_dir / h_rel_base / def_sh_name, target_sk, {}, used_cabs)
          cnt_h += 1
        except Exception:
          pass

  # 2. EFEK SKILL: Prioritas Peta Resmi GameResAlternative (a..z + zzp1_* + zzp2_*), lalu fallback regex
  patched_fx_dsts = set()
  for art_base_rel in ("Art/android", "AstcInPack/Art/android"):
    art_base = assets_root / art_base_rel
    if not art_base.exists():
      continue

    # 2a. Pasangan eksak dari GameResAlternative
    for orig_stem, skin_stem in gra["effects"].items():
      s_ch = skin_stem[0].lower()
      o_ch = orig_stem[0].lower()
      for pref, is_zzp in (("", False), ("zzp1_", True), ("zzp2_", True)):
        s_dir = f"{pref}{s_ch}"
        o_dir = f"{pref}{o_ch}"
        src_p = art_base / s_dir / f"{pref}{skin_stem}.unity3d"
        if not src_p.exists():
          continue
        orig_rel = f"{art_base_rel}/{o_dir}/{pref}{orig_stem}.unity3d"
        orig_p = get_clean_source(assets_root, orig_rel)
        if not orig_p.exists():
          alt_rel = f"{art_base_rel}/{o_dir}/{pref}{orig_stem}_add.unity3d"
          alt_p = get_clean_source(assets_root, alt_rel)
          if alt_p.exists():
            orig_rel, orig_p = alt_rel, alt_p
        if orig_p.exists():
          dst_p = pack_dir / orig_rel
          if orig_rel.lower() in patched_fx_dsts:
            continue
          try:
            patch_bundle_to_default(src_p, orig_p, dst_p, target_sk, {}, used_cabs)
            patched_fx_dsts.add(orig_rel.lower())
            if is_zzp:
              cnt_zzp += 1
            else:
              cnt_fx += 1
          except Exception as e:
            print(clr(f"  [ERR gra-fx] {src_p.name}: {e}", C_RED))
            er += 1

    # 2b. Fallback regex untuk sisa file efek yang tidak ada di GameResAlternative
    for sub in sorted(art_base.iterdir()):
      if not sub.is_dir() or sub.name == "h":
        continue
      sub_name = sub.name
      is_zzp = sub_name.startswith(("zzp1_", "zzp2_"))
      is_letter = len(sub_name) == 1 and sub_name.isalpha()
      if not (is_zzp or is_letter):
        continue

      for f in sub.iterdir():
        if not f.is_file():
          continue
        low_n = f.name.lower()
        if not fx_re.match(low_n):
          continue
        if f"_{target_sk}_" not in low_n and f"_{target_sk}." not in low_n:
          continue

        base_equiv = re.sub(rf"_{re.escape(target_sk)}(_add)?\.unity3d$", ".unity3d", f.name, flags=re.I)
        orig_rel = f"{art_base_rel}/{sub_name}/{base_equiv}"
        orig_fx = get_clean_source(assets_root, orig_rel)
        if not orig_fx.exists():
          alt_equiv = re.sub(rf"_{re.escape(target_sk)}_add\.unity3d$", "_add.unity3d", f.name, flags=re.I)
          alt_rel = f"{art_base_rel}/{sub_name}/{alt_equiv}"
          alt_orig = get_clean_source(assets_root, alt_rel)
          if alt_orig.exists():
            orig_rel, orig_fx = alt_rel, alt_orig

        if orig_fx.exists() and orig_rel.lower() not in patched_fx_dsts:
          dst_fx = pack_dir / orig_rel
          try:
            patch_bundle_to_default(f, orig_fx, dst_fx, target_sk, {}, used_cabs)
            patched_fx_dsts.add(orig_rel.lower())
            if is_zzp:
              cnt_zzp += 1
            else:
              cnt_fx += 1
          except Exception as e:
            print(clr(f"  [ERR fx] {f.name}: {e}", C_RED))
            er += 1
        elif not orig_fx.exists():
          raw_rel = f"{art_base_rel}/{sub_name}/{f.name}"
          if raw_rel.lower() not in patched_fx_dsts:
            dst_fx = pack_dir / raw_rel
            dst_fx.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst_fx)
            patched_fx_dsts.add(raw_rel.lower())
            if is_zzp:
              cnt_zzp += 1
            else:
              cnt_fx += 1

  # 3. UI, PORTRAIT, BANNER HD & IKON SKILL UNIVERSAL (GRA + Fallback)
  if hid_num > 0:
    for ui_rel in ("UI/android", "AstcInPack/UI/android"):
      ud = assets_root / ui_rel
      if not ud.exists():
        continue
      for ui_pref in ("Hero", "Atlas_HQHeroAtlas"):
        s_tag, s_file, d_tag, d_file = _find_ui_bundle_pair(ud, ui_pref, hid_num, ui_target_num)
        if s_file and d_file:
          orig_ui = get_clean_source(assets_root, f"{ui_rel}/{d_file.name}")
          dst_ui = pack_dir / ui_rel / d_file.name
          try:
            patch_ui_bundle(s_file, orig_ui if orig_ui.exists() else d_file, dst_ui, s_tag, d_tag, used_cabs)
            cnt_ui += 1
          except Exception as e:
            print(clr(f"  [ERR ui] {s_file.name}: {e}", C_RED))
            er += 1
      try:
        cnt_icon += patch_skin_skill_icons(assets_root, ui_rel, pack_dir, hid_num, target_sk, gra["icons"])
      except Exception as e:
        print(clr(f"  [ERR icon] {e}", C_RED))

  # 4. AUDIO BANKS + PATCH BKHD SoundBankID + PATCH HIRC Event IDs (dari GameResAlternative)
  aud_dir = assets_root / "Audio/android"
  if aud_dir.exists() and hid_num > 0:
    for af, mapped_name in _find_audio_banks(aud_dir, hid_num, ui_target_num):
      dst = pack_dir / "Audio/android" / mapped_name
      orig_aud = get_clean_source(assets_root, f"Audio/android/{mapped_name}")
      cnt_ev += patch_bnk_audio(af, dst, gra["events"], orig_aud if orig_aud.exists() else None)
      cnt_aud += 1

  if ext_warnings:
    print(clr("  [WARN] External CAB belum terpetakan:", C_YELLOW))
    for w in ext_warnings[:5]:
      print(clr(f"    - {w}", C_YELLOW))

  zp = out_dir / f"{safe_title}.zip"
  with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as zf:
    for f in sorted(pack_dir.rglob("*")):
      if f.is_file():
        zf.write(f, arcname=f.relative_to(stage_root).as_posix())

  print()
  print(clr("  " + "─" * 42, C_DIM + C_CYAN))
  print("  " + clr("PILIH METODE PEMASANGAN:", C_BOLD + C_CYAN))
  print("  " + clr("[1]", C_BOLD + C_GREEN) + " " + clr("ROOT", C_BOLD + C_WHITE) + "     " + clr("- Langsung pasang ke dragon2017/assets", C_DIM + C_WHITE))
  print("  " + clr("[2]", C_BOLD + C_YELLOW) + " " + clr("NON ROOT", C_BOLD + C_WHITE) + " " + clr("- Manual (simpan ZIP di Download)", C_DIM + C_WHITE))
  print(clr("  " + "─" * 42, C_DIM + C_CYAN))
  while True:
    mode_sel = input("  Pilih [1/2]: ").strip()
    if mode_sel in ("1", "2"):
      break
    print(clr("  Masukkan 1 (ROOT) atau 2 (NON ROOT).", C_YELLOW))

  mode_label = "NON ROOT (Manual ZIP)"
  if mode_sel == "1":
    if install_pack_root(pack_dir, assets_root, clr, C_GREEN, C_YELLOW, C_RED):
      mode_label = "ROOT (Terpasang)"
    else:
      mode_label = "NON ROOT (Fallback ZIP)"
  else:
    print(clr("  Mode NON ROOT aktif: folder MLBB tidak diubah.", C_YELLOW))

  shutil.rmtree(stage_root, ignore_errors=True)
  size_mb = zp.stat().st_size / (1024 * 1024)
  print()
  print(clr("╭" + "─" * 44 + "╮", C_GREEN))
  box_line("SCRIPT SKIN BERHASIL DIBUAT", C_BOLD + C_GREEN)
  print(clr("├" + "─" * 44 + "┤", C_GREEN))
  box_line(f"Paket  : {safe_title}", C_BOLD + C_WHITE)
  box_line(f"Mode   : {mode_label}", C_BOLD + (C_GREEN if "Terpasang" in mode_label else C_YELLOW))
  box_line(f"Model  : {cnt_h} | Efek: {cnt_fx}+{cnt_zzp} zzp", C_WHITE)
  box_line(f"UI/Bnr : {cnt_ui} | Ikon: {cnt_icon}", C_WHITE)
  box_line(f"Audio  : {cnt_aud} bnk ({cnt_ev} HIRC ev)", C_WHITE)
  box_line(f"Error  : {er} | Ukuran: {size_mb:.1f} MB", C_YELLOW)
  box_line(f"File   : {zp.name}", C_CYAN)
  print(clr("╰" + "─" * 44 + "╯", C_GREEN))
  if "Manual" in mode_label or "Fallback" in mode_label:
    print(clr("  Cara pasang manual (NON ROOT):", C_BOLD + C_CYAN))
    print(clr(f"  1. Ekstrak /sdcard/Download/{zp.name}", C_WHITE))
    print(clr("  2. Salin folder Art, UI, Audio ke:", C_WHITE))
    print(clr("     Android/data/com.mobile.legends/files/dragon2017/assets/", C_YELLOW))
  input("  Tekan Enter untuk kembali...")
