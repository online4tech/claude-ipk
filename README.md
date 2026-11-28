# claude-ipk

مستودع بلجنات Enigma2 من **Online4Tech** — كود، إصدارات IPK، وملف التحديث اللي بتقراه البلجنات من جوه الرسيفر.
Enigma2 plugins by **Online4Tech**: source, IPK releases and the update manifest the plugins read from the receiver.

| الفولدر / Folder | المحتوى / Contents |
|---|---|
| `toolkit/` | كود **Online4Tech Toolkit** (البلجن + سيرفر تليجرام + الاختبارات + أدوات التصميم والنشر) |
| `releases/toolkit/` | ملفات IPK لكل إصدار / one IPK per version |
| `update/toolkit.json` | الإصدار الحالي + مسار الـ IPK + sha256 (البلجن بيقرا ده) / what the in-plugin updater reads |

## التثبيت / Install
تلنت / SSH (أسهل طريقة، بياخد أحدث إصدار ويتأكد من sha256):
```
wget -qO- https://raw.githubusercontent.com/online4tech/claude-ipk/main/install.sh | sh
```
أو IPK مباشر:
```
opkg install https://raw.githubusercontent.com/online4tech/claude-ipk/main/releases/toolkit/enigma2-plugin-extensions-online4techtoolkit_<VERSION>_all.ipk
```
أو نزّل الملف من `releases/toolkit/` وثبّته بأي طريقة. بعد كده التحديثات من جوه البلجن: **التحديث والمعلومات ← فحص التحديثات**.

## النشر (للمطوّر) / Publishing a release
1. عدّل `VERSION` في `toolkit/plugin/.../Online4TechToolkit/version.py` وأضف سطر في `toolkit/changelog.json`.
2. شغّل الاختبارات: `for t in toolkit/tests/test_*.py; do python3 $t; done`
3. `python3 toolkit/tools/release.py .` (من جذر الريبو) — بيبني الـ IPK ويكتب `update/toolkit.json` ويحدّث `releases/` و`toolkit/`.
4. commit + push على `main`. البلجنات بتشوف الإصدار الجديد خلال يوم أو فوراً بزر "فحص التحديثات".

الملف الحقيقي الوحيد اللي البلجن بيثق فيه هو `update/toolkit.json` على فرع `main`: لو الـ sha256 أو الحجم مش مطابقين، التثبيت بيتلغي.
