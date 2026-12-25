# -*- coding: utf-8 -*-
"""各PCに入れる（配布セットの「インストール.bat」から、アプリの exe 自身が `--install` で動く）。

PowerShell・VBScript は使わない。会社のPCではセキュリティソフト（Cylance）が
PowerShell の実行を止めるため（2026-11-23 CR0579 で確認: "Cylance Script Control has blocked
PowerShell from running."）。

すること（%LOCALAPPDATA%\\ND287分割測定 に入れる。管理者の権限は要らない）:
1. 初めて入れるときは、前のやり方（ND287分割測定.bat・exe を置いたフォルダ）で使っていた
   設定（settings.json）・測定データ・機械の控え・マスタを探して写す（元は消さない・上書きしない）。
2. 配布セットの app\\ を写す（マスタ以外は新しいもので置き換え。settings.json・測定データ等には触らない）。
3. マスタ\\ は「このPCに無いファイルだけ」入れる。
4. デスクトップとスタートメニューにショートカットを作る。
結果は窓で知らせ、入れた先の install.log にも残す。
"""

import json
import os
import shutil
import sys
import time
from pathlib import Path

INSTALL_DIR_NAME = "ND287分割測定"
EXE_NAME = "nd287_bunkatsu.exe"
SHORTCUT_NAME = "ND287分割測定.lnk"
PRACTICE_SHORTCUT_NAME = "ND287分割測定（練習）.lnk"
MASTER = "マスタ"
BASIC = "BASIC"                       # 配布セットに入れる BASIC（号機ごとの基本パラメータ）
# app\\ から写すとき別扱いにするもの（無いファイルだけ入れる。このPCで直したものを上書きしない）
KEEP_DIRS = (MASTER, BASIC, "写真")    # 写真: このPCで撮り直したものは上書きしない
# 前のやり方から引き継ぐフォルダ（無いファイルだけ写す）
CARRY_DIRS = ("測定データ", "機械バックアップ", MASTER)
# 前のフォルダを探すときに入らないフォルダ
SKIP_DIRS = {".venv", "venv", ".git", "__pycache__", "node_modules", "AppData", "dist", "build",
             "配布", "測定データ", "機械バックアップ"}


class InstallError(Exception):
    pass


def default_dest():
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / INSTALL_DIR_NAME


# ---------------------------------------------------------------------------
# 古い「インストール前の控え」の片付け（2026-12-17 ゆうさん: PCの空きが溜まって遠隔作業が止まった）
# ---------------------------------------------------------------------------

BACKUP_BEFORE_GLOB = "ND287_backup_before_install_*"
BACKUP_KEEP = 2                               # PCに残す数（新しい順）
LOW_DISK_BYTES = 3 * 1024 ** 3                # これより空きが少なければ入れた報告に出す


def _tree_files(root):
    out = {}
    for r, _d, files in os.walk(root):
        for f in files:
            p = Path(r) / f
            out[str(p.relative_to(root))] = p.stat().st_size
    return out


def _tree_size(root):
    return sum(_tree_files(root).values())


def _mb(n):
    return f"{n / 1024 ** 2:,.0f} MB"


def prune_install_backups(docs=None, shared_root=None, *, keep=BACKUP_KEEP, pc=None, reachable=None,
                          shared_enabled=True):
    """Documents の「インストール前の控え」を新しい順に keep 個だけ残し、古いものは共有サーバーへ移す。

    共有の控え\\インストール前の控え\\<PC名>\\ へ写し、**写せたこと（ファイル名と大きさが全部一致）を確かめてから**
    PC側を消す。共有につながらない・写せない・確かめが合わないときは、消さずに知らせる。
    返り値は報告の行（何も無ければ空）。"""
    docs = Path(docs) if docs else Path.home() / "Documents"
    try:
        found = sorted((d for d in docs.glob(BACKUP_BEFORE_GLOB) if d.is_dir()),
                       key=lambda d: (d.stat().st_mtime, d.name), reverse=True)
    except OSError as e:
        return [f"インストール前の控えを調べられませんでした: {e}"]
    old = found[keep:]
    if not old:
        return []
    total = sum(_tree_size(d) for d in old)
    head = f"古いインストール前の控え {len(old)} 個（約 {_mb(total)}）"
    if not shared_enabled or not shared_root:
        return [head + "は、共有サーバーを使わない設定なので移せません。消していません"]
    from . import shared_sync
    reach = reachable or shared_sync.reachable
    if not reach(shared_root):
        return [head + "は、共有サーバーにつながらないので移せません。消していません（つながったときの次の入れ直しで移します）"]
    pc = pc or shared_sync.pc_name()
    dest_root = Path(shared_root) / "控え" / "インストール前の控え" / pc
    moved, failed = 0, []
    for d in old:
        try:
            dest = dest_root / d.name
            if not dest.exists():
                shutil.copytree(d, dest)
            if _tree_files(d) != _tree_files(dest):
                failed.append(f"{d.name}（写した中身が合いません）")
                continue
            shutil.rmtree(d)
            moved += 1
        except OSError as e:
            failed.append(f"{d.name}（{e}）")
    lines = []
    if moved:
        lines.append(f"{head}のうち {moved} 個を共有サーバーへ移しました（{dest_root}）。PCには新しい {keep} 個だけ残しています")
    if failed:
        lines.append("移せなかったもの（PCに残してあります。消していません）: " + "・".join(failed))
    return lines


def disk_note(path, low=LOW_DISK_BYTES):
    try:
        free = shutil.disk_usage(path).free
    except OSError:
        return ""
    if free < low:
        return f"⚠ このPCの空きが少なくなっています（残り {_mb(free)}）。遠隔作業やアプリの保存が止まる前に、いらないファイルを移すか消してください"
    return ""


def _shared_from_settings(dst):
    """入れ先の settings.json から共有の場所と使うかを読む（無ければ既定）。"""
    from . import settings as S
    root, enabled = S.DEFAULTS.get("shared_root", ""), True
    try:
        d = json.loads((Path(dst) / "settings.json").read_text(encoding="utf-8"))
        root = str(d.get("shared_root") or root)
        enabled = bool(d.get("shared_enabled", True))
    except (OSError, ValueError):
        pass
    return root, enabled


# ---------------------------------------------------------------------------
# 写す
# ---------------------------------------------------------------------------

def copy_missing(src, dst):
    """src の下のファイルを dst へ。dst に同じものがあれば写さない（上書きしない）。写した数。"""
    src, dst = Path(src), Path(dst)
    if not src.is_dir():
        return 0
    n = 0
    for root, _dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        for f in files:
            to = dst / rel / f
            if not to.exists():
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(Path(root) / f, to)
                n += 1
    return n


def same_file(a, b, chunk=1 << 20):
    """2つのファイルの中身が同じか（大きさ → 中身の順に比べる。読めなければ False）。"""
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                x, y = fa.read(chunk), fb.read(chunk)
                if x != y:
                    return False
                if not x:
                    return True
    except OSError:
        return False


def _refused_text(replaced, refused, pending):
    """置き換えを断られた時の知らせ（どのファイルか・何が替わって何が替わっていないか）。"""
    names = [name for name, _err in refused]
    exe = any(Path(n).name.lower() == EXE_NAME for n in names)
    out = ["置き換えられないファイルがあります（ほかの物が使っています）:"]
    out += [f"  ・{name}（{err}）" for name, err in refused[:20]]
    if len(refused) > 20:
        out.append(f"  …ほか {len(refused) - 20} 件")
    if exe:
        out.append("アプリの本体（nd287_bunkatsu.exe）を置き換えられません。ND287 分割測定アプリが開いていたら、閉じてから、もう一度入れてください。"
                   "開いていないのに出る時は、ほかの物（ウイルス対策の検査など）が使っています。少し待ってから、もう一度入れてください。")
    else:
        out.append("アプリは開いていなくても、ほかの物（前の回の残り・ウイルス対策の検査など）がこのファイルを使っていると出ます。"
                   "少し待ってから、もう一度入れてください。")
    out.append(f"新しい物に替わったファイル: {len(replaced)} 件" + ("（" + "、".join(replaced[:10]) + ("…" if len(replaced) > 10 else "") + "）" if replaced else ""))
    if pending:
        out.append("まだ替えていないファイル: " + "、".join(pending)
                   + "（ほかのファイルを置き換えられなかったので、アプリの本体は前のままにしてあります）")
    return "\n".join(out)


def copy_app(src, dst, report=None):
    """app\\ の中身をマスタ以外すべて写す（同じ名前は新しいもので置き換え）。置き換えたファイル数。

    2026-12-23 会社PCで、アプリは開いていないのに focas\\python32\\python.exe の1つだけ「別のプロセスが使用中」で断られ、
    記録にはファイル名が出ず、本体と focas_helper.py だけ替わった所で止まった（その python.exe の中身は新しい物と同じだった）。
      ・中身が同じファイルは、開かずに飛ばす（使われていても困らない）
      ・断られても残りを続け、最後に「どのファイルが断られたか・何が替わったか」を知らせる（InstallError）
      ・アプリの本体は最後に置き換える。ほかのファイルで断られた時は、本体を前のままにする
    report（辞書）を渡すと、replaced・same・refused・pending の一覧を入れる。"""
    src, dst = Path(src), Path(dst)
    replaced, same, refused, exe_job = [], [], [], None
    for root, dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        if rel == Path("."):
            dirs[:] = [d for d in dirs if d not in KEEP_DIRS]
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for f in files:
            frm, to = Path(root) / f, dst / rel / f
            name = str(rel / f) if rel != Path(".") else f
            if to.is_file() and same_file(frm, to):
                same.append(name)
                continue
            if rel == Path(".") and f.lower() == EXE_NAME:
                exe_job = (frm, to, name)                # 本体は最後
                continue
            try:
                shutil.copy2(frm, to)
                replaced.append(name)
            except OSError as e:                         # PermissionError（使用中）など。残りを続ける
                refused.append((name, f"{type(e).__name__}: {e}"))
    pending = []
    if exe_job is not None:
        frm, to, name = exe_job
        if refused:
            pending.append(name)
        else:
            try:
                shutil.copy2(frm, to)
                replaced.append(name)
            except OSError as e:
                refused.append((name, f"{type(e).__name__}: {e}"))
    if report is not None:
        report.update(replaced=replaced, same=same, refused=refused, pending=pending)
    if refused:
        err = InstallError(_refused_text(replaced, refused, pending))
        err.refused = [n for n, _e in refused]
        err.exe_in_use = any(Path(n).name.lower() == EXE_NAME for n in err.refused)
        raise err
    return len(replaced)


# ---------------------------------------------------------------------------
# 設定（settings.json）への登録
# ---------------------------------------------------------------------------

def _has_files(d):
    try:
        return Path(d).is_dir() and any(p.is_file() for p in Path(d).iterdir())
    except OSError:
        return False


# 特注パラ(Excel)の置き場の候補（Google ドライブ）。このPCに無ければ登録しない。2026-11-24 RC が実在を確認
CUSTOM_DIR_CANDIDATES = [r"G:\マイドライブ\特注パラメータ"]


def register_locations(dst):
    """BASIC の場所と製品データの場所を、設定に登録する。報告の行を返す。

    - param_basic_dir: 未設定、または存在しないとき、入れた BASIC（dst\\BASIC）にする。
      すでに存在する場所が入っていれば、そのまま（このPCで決めた場所を勝手に変えない）。
    - param_product_dir: 未設定のとき、会社の共有サーバの既定値にする。
    settings.json が無いPCでは、この2つだけ書いた設定を作る（足りない項目は起動時に既定値で補われる）。
    """
    from . import settings as S
    dst = Path(dst)
    sp = dst / "settings.json"
    data, existed = {}, sp.is_file()
    if existed:
        try:
            data = json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ["設定（settings.json）を読めなかったので、BASIC・製品データの場所は登録していません。"]
    lines, changed = [], False
    bd = str(data.get("param_basic_dir") or "")
    if (not bd or not Path(bd).is_dir()) and _has_files(dst / BASIC):
        data["param_basic_dir"] = str(dst / BASIC)
        lines.append(f"BASICの場所を登録しました: {dst / BASIC}")
        changed = True
    pd = str(data.get("param_product_dir") or "")
    if not pd:
        data["param_product_dir"] = S.DEFAULTS["param_product_dir"]
        lines.append(f"製品データの場所を登録しました: {data['param_product_dir']}")
        changed = True
    cd = str(data.get("param_custom_dir") or "")
    if not cd:                                   # 特注パラ(Excel。DDなど)の置き場。見つかったときだけ登録する
        for cand in CUSTOM_DIR_CANDIDATES:
            if Path(cand).is_dir():
                data["param_custom_dir"] = cand
                lines.append(f"特注パラの場所を登録しました: {cand}")
                changed = True
                break
    if changed:
        if existed:
            shutil.copy2(sp, dst / "settings.json.bak_install")
        tmp = sp.with_name(sp.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, sp)
    return lines


# ---------------------------------------------------------------------------
# 前のやり方で使っていたフォルダ
# ---------------------------------------------------------------------------

def is_old_install(d):
    d = Path(d)
    return (d / "settings.json").is_file() and (
        (d / "ND287分割測定.bat").is_file() or (d / "nd287_app").is_dir() or (d / EXE_NAME).is_file())


def default_roots():
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    roots = [(home / "Desktop", 4), (home / "Documents", 4), (home / "Downloads", 4)]
    od = os.environ.get("OneDrive")
    if od:
        roots += [(Path(od) / "Desktop", 4), (Path(od) / "Documents", 4)]
    roots.append((home, 1))
    return roots


def find_old_install(roots=None, exclude=()):
    """前に使っていたフォルダ。いくつもあれば settings.json が一番新しいもの。無ければ None。"""
    roots = default_roots() if roots is None else roots
    excl = {os.path.normcase(os.path.abspath(str(e))) for e in exclude if e}
    found = {}
    for root, depth in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        base = len(root.parts)
        for cur, dirs, _files in os.walk(root):
            curp = Path(cur)
            if len(curp.parts) - base >= depth:
                dirs[:] = []
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            key = os.path.normcase(os.path.abspath(cur))
            if key in excl or key in found:
                continue
            if is_old_install(curp):
                try:
                    found[key] = (curp, (curp / "settings.json").stat().st_mtime)
                except OSError:
                    pass
    if not found:
        return None
    return max(found.values(), key=lambda t: t[1])[0]


def migrate(old, dst):
    """前のフォルダから引き継ぐ（新しい場所に設定がまだ無いときだけ）。報告の行。"""
    old, dst = Path(old), Path(dst)
    if (dst / "settings.json").exists():
        return []
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(old / "settings.json", dst / "settings.json")
    parts = ["設定（settings.json）"]
    for sub in CARRY_DIRS:
        c = copy_missing(old / sub, dst / sub)
        if c:
            parts.append(f"{sub}（{c} 件）")
    return [f"前の場所から引き継ぎました: {'・'.join(parts)}",
            f"  前の場所: {old}（元のファイルは消していません）"]


# ---------------------------------------------------------------------------
# ショートカット（Windows の IShellLink を ctypes で呼ぶ。PowerShell を使わない）
# ---------------------------------------------------------------------------

def create_shortcut(lnk, target, workdir="", desc="", args=""):
    import ctypes
    from ctypes import HRESULT, POINTER, WINFUNCTYPE, byref, c_int, c_void_p, c_wchar_p

    class GUID(ctypes.Structure):
        _fields_ = [("d1", ctypes.c_ulong), ("d2", ctypes.c_ushort), ("d3", ctypes.c_ushort),
                    ("d4", ctypes.c_ubyte * 8)]

    ole32 = ctypes.OleDLL("ole32")

    def guid(s):
        g = GUID()
        ole32.CLSIDFromString(c_wchar_p(s), byref(g))
        return g

    def method(obj, index, *argtypes):
        vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        fn = WINFUNCTYPE(HRESULT, c_void_p, *argtypes)(vtbl[index])
        return lambda *a: fn(obj, *a)

    try:
        ole32.CoInitialize(None)
    except OSError:
        pass                                # すでに初期化されている（Qt など）
    link = c_void_p()
    ole32.CoCreateInstance(byref(guid("{00021401-0000-0000-C000-000000000046}")), None, 1,
                           byref(guid("{000214F9-0000-0000-C000-000000000046}")), byref(link))
    try:
        method(link, 20, c_wchar_p)(str(target))                 # SetPath
        if workdir:
            method(link, 9, c_wchar_p)(str(workdir))             # SetWorkingDirectory
        if desc:
            method(link, 7, c_wchar_p)(str(desc))                # SetDescription
        if args:
            method(link, 11, c_wchar_p)(str(args))               # SetArguments
        pf = c_void_p()
        iid_pf = guid("{0000010B-0000-0000-C000-000000000046}")          # IPersistFile
        method(link, 0, c_void_p, POINTER(c_void_p))(ctypes.addressof(iid_pf), byref(pf))  # QueryInterface
        try:
            Path(lnk).parent.mkdir(parents=True, exist_ok=True)
            method(pf, 6, c_wchar_p, c_int)(str(lnk), 1)          # IPersistFile::Save
        finally:
            method(pf, 2)()                                      # Release
    finally:
        method(link, 2)()                                        # Release


def shortcut_places():
    out = []
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    desktop = home / "Desktop"
    od = os.environ.get("OneDrive")
    if not desktop.is_dir() and od and (Path(od) / "Desktop").is_dir():
        desktop = Path(od) / "Desktop"
    out.append(desktop)
    appdata = os.environ.get("APPDATA")
    if appdata:
        out.append(Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return out


# ---------------------------------------------------------------------------
# 全体
# ---------------------------------------------------------------------------

def install(src, dst=None, *, roots=None, shortcuts=True, make_shortcut=None, prune=False,
            docs_dir=None, shared_root=None, shared_enabled=True, reachable=None):
    """src（配布セットの app\\）を dst に入れる。報告の行を返す。失敗は InstallError。"""
    src = Path(src)
    dst = Path(dst) if dst else default_dest()
    if not (src / EXE_NAME).is_file():
        raise InstallError(f"入れるファイル（{EXE_NAME}）が {src} にありません。配布セットのフォルダごとコピーしてください。")
    if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
        raise InstallError("入れ終わったアプリのフォルダからは、入れ直せません。配布セットの「インストール.bat」を使ってください。")
    update = (dst / EXE_NAME).is_file()
    dst.mkdir(parents=True, exist_ok=True)
    lines = []
    if not (dst / "settings.json").exists():
        old = find_old_install(roots, exclude=(dst, src, src.parent))
        if old is not None:
            lines += migrate(old, dst)
    rep = {}
    copy_app(src, dst, rep)
    lines.append(f"アプリのファイル: 新しい物に替えた {len(rep.get('replaced', []))} 件・中身が同じで触らなかった {len(rep.get('same', []))} 件")
    added = copy_missing(src / MASTER, dst / MASTER)
    lines.append(f"マスタ: 新しく入れたもの {added} 件" if added else "マスタ: このPCのものをそのまま使います")
    if (src / BASIC).is_dir():
        nb = copy_missing(src / BASIC, dst / BASIC)
        lines.append(f"BASIC: 新しく入れたもの {nb} 件" if nb else "BASIC: このPCのものをそのまま使います")
    if (src / "写真").is_dir():                        # はじめてモードの写真（このPCで差し替えたものは残す）
        npic = copy_missing(src / "写真", dst / "写真")
        lines.append(f"写真: 新しく入れたもの {npic} 枚" if npic else "写真: このPCのものをそのまま使います")
    lines += register_locations(dst)
    focas = (dst / "focas" / "python32" / "python.exe").is_file() and (dst / "focas" / "Fwlib32.dll").is_file()
    lines.append("FOCAS（機械と直接つなぐ）: 使えます（32bit Python と Fwlib32.dll も入れました）" if focas
                 else "FOCAS（機械と直接つなぐ）: この配布セットには入っていません")
    if shortcuts:
        mk = make_shortcut or create_shortcut
        made = []
        for place in shortcut_places():
            try:
                mk(place / SHORTCUT_NAME, dst / EXE_NAME, dst, "ND287 分割測定アプリ")
                mk(place / PRACTICE_SHORTCUT_NAME, dst / EXE_NAME, dst,
                   "ND287 分割測定アプリ（練習モード。本番の設定・データ・機械は変えません）", "--practice")
                made.append(str(place))
            except Exception as e:                       # ショートカットが作れなくてもアプリは入っている
                lines.append(f"ショートカットを作れませんでした（{place}）: {e}")
        if made:
            lines.append("ショートカット: デスクトップ・スタートメニューの「ND287分割測定」と「ND287分割測定（練習）」")
    if prune:                                            # 古いインストール前の控えを共有へ移す（失敗しても入れた結果は変えない）
        try:
            if shared_root is None:
                shared_root, shared_enabled = _shared_from_settings(dst)
            lines += prune_install_backups(docs_dir, shared_root, reachable=reachable,
                                           shared_enabled=shared_enabled)
        except Exception as e:                           # noqa: BLE001
            lines.append(f"古いインストール前の控えの片付けでエラー: {e}（消していません）")
        note = disk_note(dst)
        if note:
            lines.append(note)
    head = f"ND287 分割測定アプリを{'更新しました' if update else '入れました'}。\n場所: {dst}"
    return [head] + lines


def write_log(dst, text):
    try:
        dst.mkdir(parents=True, exist_ok=True)
        with open(dst / "install.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + text + "\n\n")
    except OSError:
        pass


def wait_pid(pid, timeout=60.0):
    """アプリ（pid）が閉じるのを待つ。閉じたら True。Windows 以外・見つからないときはすぐ True。"""
    if sys.platform != "win32" or not pid:
        return True
    import ctypes
    SYNCHRONIZE = 0x00100000
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not h:
        return True                                      # もう閉じている
    try:
        return k32.WaitForSingleObject(h, int(timeout * 1000)) == 0
    finally:
        k32.CloseHandle(h)


def _arg(argv, name):
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def main(argv=None):
    """`nd287_bunkatsu.exe --install [--quiet] [--dest フォルダ] [--wait-pid N] [--start]`。終了コード 0=入れた / 1=失敗。

    --wait-pid: アプリの「新しい版を入れる」から。そのアプリが閉じるのを待ってから入れる（exe を置き換えられるように）。
    --start: 入れ終わったら、入れたアプリを起動する。"""
    argv = list(sys.argv[1:] if argv is None else argv)
    quiet = "--quiet" in argv
    dst = default_dest()
    if _arg(argv, "--dest"):
        dst = Path(_arg(argv, "--dest"))
    from . import settings as S
    src = S.app_dir()
    pid = _arg(argv, "--wait-pid")
    if pid and pid.isdigit():
        wait_pid(int(pid))
    text, ok = "", False
    for _attempt in range(10):                           # 閉じた直後は exe がまだ放されていないことがある
        try:
            text, ok = "\n".join(install(src, dst, prune=True)), True
            break
        except InstallError as e:
            text, ok = f"入れられませんでした。\n\n{e}", False
            if not pid or not getattr(e, "exe_in_use", False):     # 本体が使用中の時だけ待ってやり直す（閉じた直後）
                break
            time.sleep(2)
        except Exception as e:                           # 想定外も、窓で知らせる（黙って落ちない）
            text, ok = f"入れられませんでした。\n\n{type(e).__name__}: {e}", False
            break
    write_log(dst, text)
    try:                                                 # インストール.bat が終わりに見せる（毎回上書き。--quiet の時は窓が無いのでこれで知らせる）
        # 読むのは インストール.bat（CP932 の窓へ type する）だけ。UTF-8 で書くと窓で文字化けする（12-25 US2788）
        (dst / "install_last.txt").write_bytes((text + "\n").encode("cp932", errors="replace"))
    except OSError:
        pass
    start = ok and "--start" in argv
    if start:
        text += "\n\nOK を押すと、アプリを開きます。"
    if quiet:
        if sys.stdout is not None:                       # 窓だけの exe には文字を出す先が無い（結果は install.log）
            print(text)
    else:
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        box = QtWidgets.QMessageBox.information if ok else QtWidgets.QMessageBox.critical
        box(None, "ND287 分割測定アプリ インストール", text)
        del app
    if start:
        import subprocess
        try:
            from .shared_sync import child_env
            subprocess.Popen([str(dst / EXE_NAME)], cwd=str(dst), close_fds=True, env=child_env())
        except OSError as e:
            write_log(dst, f"入れたあとアプリを開けませんでした: {e}")
    return 0 if ok else 1
