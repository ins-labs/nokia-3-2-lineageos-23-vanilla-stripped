import os, sys
ROOT="/downloads/root"; S=os.path.join(ROOT,"system")
AUD=os.path.join(S,"product/media/audio"); OVL=os.path.join(S,"product/overlay")
KEEP_RING={"Orion.ogg","CyanTone.ogg","Argon.ogg","Oxygen.ogg"}
KEEP_ALARM={"Hassium.ogg","CyanAlarm.ogg","Alarm_Beep_01.ogg","Timer.ogg"}
KEEP_OVL={"treble-overlay-nokia-nokia_3_2.apk"}
# final keep-out list (no dangling UI surface)
PATHS=[
 # apexes
 "system_ext/apex/com.android.vndk.v28.apex","system_ext/apex/com.android.vndk.v29.apex",
 "system_ext/apex/com.android.vndk.v31.apex","system_ext/apex/com.android.vndk.v32.apex",
 "system_ext/apex/com.android.vndk.v33.apex","system_ext/apex/com.android.vndk.v34.apex",
 "apex/com.android.virt.apex",
 # dead scripts / CJK fonts
 "fonts/NotoSansCJK-Regular.ttc","fonts/NotoSerifCJK-Regular.ttc","fonts/NotoSerifHentaigana.ttf",
 "fonts/NotoSansCuneiform-Regular.ttf","fonts/NotoSansEgyptianHieroglyphs-Regular.ttf","fonts/NotoSansGrantha-Regular.ttf",
 # vim
 "system_ext/usr/share/vim","system_ext/bin/vim","system_ext/etc/vimrc",
 # setup / provisioning / AOSP apps that Chrome+Gapps replace
 "system_ext/priv-app/LineageSetupWizard","priv-app/ManagedProvisioning",
 "product/app/Glimpse","product/app/Twelve","product/app/Etar","product/app/Jelly","product/app/Camelot",
 "product/app/ExactCalculator","product/app/Recorder","product/app/PhotoTable",
 # stubs with no UI surface
 "app/Stk","priv-app/Tag","priv-app/BackupRestoreConfirmation","priv-app/MediaProviderLegacy",
 "app/SimAppDialog","app/CarrierDefaultApp","app/QcRilAm","app/BluetoothMidiService","app/SecureElement",
 "app/PartnerBookmarksProvider","app/PacProcessor","app/BookmarkProvider","app/CameraExtensionsProxy",
 "app/WallpaperBackup","system_ext/app/WAPPushManager","system_ext/app/LocalContactsBackup",
]
def stat(p):
    st=os.lstat(p); 
    if os.path.islink(p) or not os.path.isdir(p): return st.st_blocks*512,1,1
    sz=st.st_blocks*512; nf=0; ne=1
    for dp,dn,fn in os.walk(p):
        for n in dn+fn:
            q=os.path.join(dp,n)
            try: s2=os.lstat(q)
            except OSError: continue
            sz+=s2.st_blocks*512; ne+=1
            if os.path.islink(q) or not os.path.isdir(q): nf+=1
    return sz,nf,ne
items=[]
for rel in PATHS:
    p=os.path.join(S,rel)
    if not os.path.lexists(p): sys.exit("MISSING "+rel)
    items.append((rel,p))
for sub,keep in (("ringtones",KEEP_RING),("alarms",KEEP_ALARM)):
    d=os.path.join(AUD,sub)
    for f in sorted(os.listdir(d)):
        if f not in keep: items.append((f"audio/{sub}/{f}",os.path.join(d,f)))
for f in sorted(os.listdir(OVL)):
    if f.startswith("treble-overlay-") and f not in KEEP_OVL:
        items.append((f"overlay/{f}",os.path.join(OVL,f)))
files=[];dirs=[];tot=0;nfi=0;nin=0
for rel,p in items:
    b,nf,ne=stat(p); tot+=b; nfi+=nf; nin+=ne
    if os.path.islink(p) or not os.path.isdir(p): files.append(p)
    else:
        for dp,dn,fn in os.walk(p):
            for n in fn: files.append(os.path.join(dp,n))
            for n in dn: dirs.append(os.path.join(dp,n))
            dirs.append(dp)
files.sort(key=lambda p:p.count("/"),reverse=True)
dirs.sort(key=lambda p:p.count("/"),reverse=True)
with open("cmds3.txt","w") as fh:
    for p in files: fh.write("rm "+p[len(ROOT):]+"\n")
    for p in dirs: fh.write("rmdir "+p[len(ROOT):]+"\n")
print(f"items={len(items)} bytes={tot/1e6:.1f}MB files={nfi} inodes={nin} rm={len(files)} rmdir={len(dirs)}")
