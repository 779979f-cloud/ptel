[app]

title = Shop Manager
package.name = shopmanager
package.domain = org.yousef
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,db,ttf,otf
version = 1.1.0

orientation = portrait
fullscreen = 0

# الأيقونة وشاشة التحميل الأولى (قبل تشغيل بايثون)
icon.filename = %(source.dir)s/assets/icon.png
presplash.filename = %(source.dir)s/assets/logo.png
presplash.color = #0A4BD6

# python-bidi مثبّت على 0.4.2 (نسخة بايثون صرفة)، لأن النسخ الأحدث مكتوبة بلغة Rust ولا تُبنى مع p4a.
requirements = python3==3.11.5,hostpython3==3.11.5,kivy==2.3.0,kivymd==1.2.0,pillow,pyjnius,arabic-reshaper==3.0.0,python-bidi==0.4.2,six

android.permissions = INTERNET,CAMERA,CALL_PHONE,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE

android.api = 33
android.minapi = 21
android.buildtools = 33.0.2
android.ndk = 25b
android.ndk_api = 21

p4a.branch = v2024.01.21

android.archs = arm64-v8a,armeabi-v7a
android.wakelock = False
android.copy_libs = 1
android.accept_sdk_license = True
android.debug_artifact = apk

[buildozer]

log_level = 2
warn_on_root = 0
