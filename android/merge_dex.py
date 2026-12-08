"""把 classes.dex 塞进 aapt2 生成的 APK，保留原有资源条目。"""
import sys
import zipfile

src_apk, dex, dst_apk = sys.argv[1], sys.argv[2], sys.argv[3]

with zipfile.ZipFile(src_apk, "r") as zin:
    items = [(i, zin.read(i.filename)) for i in zin.infolist()]

with zipfile.ZipFile(dst_apk, "w") as zout:
    names = set()
    for info, data in items:
        names.add(info.filename)
        zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
        zi.compress_type = info.compress_type
        zi.external_attr = info.external_attr
        zout.writestr(zi, data)
    if "classes.dex" in names:
        raise SystemExit("APK 里已经有 classes.dex")
    with open(dex, "rb") as fh:
        blob = fh.read()
    zi = zipfile.ZipInfo("classes.dex")
    zi.compress_type = zipfile.ZIP_STORED
    zi.external_attr = 0o644 << 16
    zout.writestr(zi, blob)
print("packed", dst_apk)