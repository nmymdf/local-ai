import json,os,shutil,sys,torch
from safetensors import safe_open
from safetensors.torch import save_file
B,C,O=sys.argv[1:4]
os.makedirs(O,exist_ok=True)
for f in os.listdir(C):
    s=os.path.join(C,f)
    if f.endswith(".safetensors"): continue
    (shutil.copytree(s,os.path.join(O,f),dirs_exist_ok=True) if os.path.isdir(s) else shutil.copy(s,O))
cfg=json.load(open(C+"/config.json")); b=json.load(open(B+"/config.json"))
print("spk",cfg["talker_config"].get("spk_id")); cfg["speaker_encoder_config"]=b["speaker_encoder_config"]; json.dump(cfg,open(O+"/config.json","w"),ensure_ascii=False,indent=1)
t={}
with safe_open(C+"/model.safetensors","pt") as f:
    for k in f.keys(): t[k]=f.get_tensor(k)
with safe_open(B+"/model.safetensors","pt") as f:
    n=0
    for k in f.keys():
        if k.startswith("speaker_encoder."): t[k]=f.get_tensor(k); n+=1; 
print("enc tensors",n); save_file(t,O+"/model.safetensors",metadata={"format":"pt"})
