#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
stage="$(mktemp -d)"
flutter create --platforms=android --org id.team --project-name itats_admin --no-pub "$stage/itats_admin"
cp main.dart "$stage/itats_admin/lib/main.dart"
cd "$stage/itats_admin"
flutter pub add 'webview_flutter:^4.10.0' 'local_auth:^3.0.0' 'shared_preferences:^2.5.3'
python3 - <<'PY'
from pathlib import Path
base=Path('android/app/src/main')
p=base/'AndroidManifest.xml'
s=p.read_text().replace('<application','<uses-permission android:name="android.permission.INTERNET"/>\n    <uses-permission android:name="android.permission.USE_BIOMETRIC"/>\n    <application android:allowBackup="false" android:usesCleartextTraffic="false"').replace('android:label="itats_admin"','android:label="ITATS Reminder Admin"')
p.write_text(s)
p=next(base.rglob('MainActivity.kt'))
p.write_text("""package id.team.itats_admin
import io.flutter.embedding.android.FlutterFragmentActivity

class MainActivity: FlutterFragmentActivity()
""")
for p in base.glob('res/values*/styles.xml'):
    import re
    p.write_text(re.sub('parent="[^"]+"','parent="Theme.AppCompat.DayNight.NoActionBar"',p.read_text()))
p=Path('android/app/build.gradle.kts')
p.write_text(p.read_text().replace('minSdk = flutter.minSdkVersion','minSdk = maxOf(24, flutter.minSdkVersion)'))
for p in base.glob('res/mipmap-*/ic_launcher.png'):
    p.unlink()
d=base/'res/mipmap'
d.mkdir(exist_ok=True)
(d/'ic_launcher.xml').write_text("""<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp" android:viewportWidth="108" android:viewportHeight="108">
<path android:fillColor="#04142e" android:pathData="M0,0h108v108H0z"/>
<path android:fillColor="#1464ff" android:pathData="M49,26a5,5 0,0 1,10 0 Q76,30 76,50 L76,62 Q76,67 82,71 Q85,77 78,77 H30 Q23,77 26,71 Q32,67 32,62 V50 Q32,30 49,26 M45,80 H63 Q54,97 45,80"/>
<path android:fillColor="#ffffff" android:pathData="M36,53 L42,48 L51,57 L86,33 L51,69z"/>
<path android:fillColor="#28f4ed" android:pathData="M77,39 L86,33 L79,41z"/>
</vector>""")
PY
dart analyze lib --no-fatal-warnings
flutter build apk --release --build-name=1.0.2 --build-number="${GITHUB_RUN_NUMBER:-1}"
apk=build/app/outputs/flutter-apk/app-release.apk
tools="$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -1)"
"$tools/apksigner" verify "$apk"
"$tools/aapt" dump badging "$apk" > /tmp/itats-badging.txt
grep "^package: name='id.team.itats_admin'" /tmp/itats-badging.txt
grep -F "application-label:'ITATS Reminder Admin'" /tmp/itats-badging.txt
cp "$apk" "$OLDPWD/ITATS-Reminder-Admin-universal.apk"
flutter build apk --release --target-platform android-arm64 --build-name=1.0.2 --build-number="${GITHUB_RUN_NUMBER:-1}"
"$tools/apksigner" verify "$apk"
"$tools/aapt" dump badging "$apk" > /tmp/itats-arm.txt
grep -F "application-label:'ITATS Reminder Admin'" /tmp/itats-arm.txt
grep -F "native-code: 'arm64-v8a'" /tmp/itats-arm.txt
cp "$apk" "$OLDPWD/ITATS-Reminder-Admin-arm64.apk"
