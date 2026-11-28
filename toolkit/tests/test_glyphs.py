"""Every character the UI can draw must exist in the bundled Tajawal fonts (a missing glyph shows as an empty box)."""
import ast, glob, os
from fontTools.ttLib import TTFont
P = os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions", "Online4TechToolkit")
cms = [set(TTFont(os.path.join(P, "fonts", f)).getBestCmap()) for f in ("Tajawal-Medium.ttf", "Tajawal-Bold.ttf")]
bad = {}
for f in glob.glob(P + "/*.py"):
    for node in ast.walk(ast.parse(open(f, encoding="utf-8").read())):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for c in node.value:
                if c not in "\n\t\r" and not all(ord(c) in cm for cm in cms):
                    bad.setdefault(c, set()).add(os.path.basename(f))
assert not bad, {hex(ord(c)): sorted(v) for c, v in bad.items()}
print("GLYPHS OK")
