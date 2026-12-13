"""Write build/version_info.txt (Windows file properties for FastDM.exe)."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
text = open(os.path.join(ROOT, "app", "fastdm", "__init__.py"), encoding="utf-8").read()
version = sys.argv[1] if len(sys.argv) > 1 else re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)
nums = [int(x) for x in re.findall(r"\d+", version)][:4]
nums += [0] * (4 - len(nums))
tup = ", ".join(map(str, nums))
content = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tup}), prodvers=({tup}), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'FastDM'),
      StringStruct('FileDescription', 'FastDM Download Manager'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'FastDM'),
      StringStruct('OriginalFilename', 'FastDM.exe'),
      StringStruct('ProductName', 'FastDM'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
with open(os.path.join(ROOT, "build", "version_info.txt"), "w", encoding="utf-8") as f:
    f.write(content)
print("version info", version)
