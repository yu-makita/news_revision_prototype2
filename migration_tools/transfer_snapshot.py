"""Windows DPAPIで移行データを暗号化保存する。平文の代替保存はしない。"""
import ctypes
import json
import os
import tempfile
from datetime import datetime,timezone
from pathlib import Path

MAX_BYTES=512*1024*1024

class SnapshotError(RuntimeError):
    pass

# Windowsユーザーに結び付けて暗号化・認証復号する関数
def crypt(data,protect):
    if os.name!="nt":raise SnapshotError("snapshot_windows_dpapi_required")
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[("length",wintypes.DWORD),("data",ctypes.POINTER(ctypes.c_ubyte))]
    memory=ctypes.create_string_buffer(data)
    original=Blob(len(data),ctypes.cast(memory,ctypes.POINTER(ctypes.c_ubyte)));result=Blob()
    fn=ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    fn.restype=wintypes.BOOL
    # UI禁止。スナップショットにパスワード・DSNは含めない。
    if not fn(ctypes.byref(original),None,None,None,None,1,ctypes.byref(result)):
        raise SnapshotError("snapshot_encryption_or_decryption_failed")
    try:return ctypes.string_at(result.data,result.length)
    finally:
        ctypes.windll.kernel32.LocalFree.argtypes=[ctypes.c_void_p]
        ctypes.windll.kernel32.LocalFree.restype=ctypes.c_void_p
        ctypes.windll.kernel32.LocalFree(result.data)

# 参照元・移行先・範囲を固定する識別情報を作る関数
def binding(source_ref,target_ref,environment_id,scope):
    return dict(source_ref=source_ref,target_ref=target_ref,environment_id=environment_id,scope=scope)

# 再取得不要の暗号化スナップショットを原子的に保存する関数
def save(directory,package,pins):
    directory=Path(directory)
    if directory.is_symlink() or getattr(directory,"is_junction",lambda:False)():raise SnapshotError("snapshot_linked_directory_forbidden")
    directory.mkdir(exist_ok=True)
    content=dict(version=1,created_at=datetime.now(timezone.utc).isoformat(),binding=pins,package=package)
    encrypted=crypt(json.dumps(content,ensure_ascii=False,separators=(",",":")).encode(),True)
    if len(encrypted)>MAX_BYTES:raise SnapshotError("snapshot_size_limit_exceeded")
    path=directory/"transfer_snapshot.dpapi"
    temporary=None
    try:
        # 並列実行や前回中断の一時ファイルと衝突しない。ディスクには暗号文だけを書く。
        with tempfile.NamedTemporaryFile(dir=directory,prefix="transfer_snapshot.",suffix=".dpapi.tmp",delete=False) as stream:
            temporary=Path(stream.name);stream.write(encrypted)
        temporary.chmod(0o600)
        os.replace(temporary,path)
    finally:
        if temporary is not None and temporary.exists():temporary.unlink()
    return content["created_at"]

# DBへ接続せず既存スナップショットを検証して復元する関数
def load(directory,pins):
    path=Path(directory)/"transfer_snapshot.dpapi"
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES:
        raise SnapshotError("snapshot_missing_or_invalid")
    try:
        content=json.loads(crypt(path.read_bytes(),False))
        if content["version"]!=1 or content["binding"]!=pins:raise ValueError()
        return content["package"],content["created_at"]
    except Exception:raise SnapshotError("snapshot_invalid_or_wrong_environment") from None
