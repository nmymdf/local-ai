"""把官方 Serena 的聲線向量直接寫死在聲線辨識的最後一層：不管給什麼參考音，出來都是她本人。"""
import os,shutil,torch
from safetensors import safe_open
from safetensors.torch import save_file
O="cv_serena"; os.makedirs(O,exist_ok=True)
for f in os.listdir("cv"):
    s="cv/"+f
    if f=="model.safetensors": continue
    shutil.copytree(s,O+"/"+f,dirs_exist_ok=True) if os.path.isdir(s) else shutil.copy(s,O)
t={}
with safe_open("cv/model.safetensors","pt") as f:
    for k in f.keys(): t[k]=f.get_tensor(k)
print([(k,tuple(v.shape)) for k,v in t.items() if "speaker_encoder.fc" in k])
row=t["talker.model.codec_embedding.weight"][3066]
t["speaker_encoder.fc.weight"]=torch.zeros_like(t["speaker_encoder.fc.weight"]); t["speaker_encoder.fc.bias"]=row.clone().to(t["speaker_encoder.fc.bias"].dtype)
save_file(t,O+"/model.safetensors",metadata={"format":"pt"})
