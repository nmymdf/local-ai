"""用真模型練一段英文，看會不會好好回答、糾正、用中文幫忙。用法：python tests/eval_practice.py llama-server 模型.gguf"""
import sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import agent as ag
from butler.db import DB
from butler.llm import Engine
d = Path(tempfile.mkdtemp()); db = DB(d / "x.db"); db.set("name", "Archie")
e = Engine(sys.argv[1], sys.argv[2]); e.start()
try:
    from butler import practice
    # （講的話, 應該出現的字；空白＝這句沒錯，不可以改）
    C = [("I want drink a hot coffee, please.", "want to drink|like a hot|like to drink|like to have|have a hot"), ("How many money?", "how much"), ("Yes, I have two bag.", "two bags"), ("Window seat, please.", ""), ("He go to school every day", "goes"),
         ("I am agree with you.", "i agree"), ("What time is breakfast?", ""), ("I have a sore throat.", ""), ("Yesterday I buy a new shirt", "bought"), ("Can you speak slowly?", ""), ("My daughter live in America", "lives|living"), ("Black coffee.", ""),
         ("I'm very like hiking", "like hiking|enjoy hiking|love hiking"), ("It started two days ago", ""), ("Where can I take the bus to airport", "the airport"), ("I'm just looking, thanks", ""), ("There have many people", "there are|there were")]
    good = 0
    for x, want in C:
        b = practice.correct(e, x); same = practice._plain(b) == practice._plain(x) or not b
        ok = same if not want else any(w in b.lower() for w in want.split("|")); good += ok; print("對" if ok else "✗", x, "→", b or "（沒錯）", flush=True)
    print("糾正", good, "/", len(C))
    for scene, talk in (("coffee", ["I want drink a hot coffee, please.", "How many money?", "我想說不要加糖，英文怎麼講？", "No sugar, please. Thank you!"]), ("airport", ["Yes, I have two bag.", "Window seat, please."])):
        a = ag.Agent(db, e); print("\n====", scene, "\nAI：", a.practice(scene))
        for x in talk:
            t = time.time(); r = a.ask(x, aloud=True); print("我：", x, "\nAI：", r if isinstance(r, str) else getattr(r, "text", r), f"（{time.time() - t:.0f} 秒）", flush=True)
    print("\n記下的糾正：", [(r["said"], r["better"]) for r in db.q("SELECT said,better FROM practice")])
finally:
    e.close()
