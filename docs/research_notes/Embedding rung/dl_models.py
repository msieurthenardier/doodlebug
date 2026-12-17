import json, os
from huggingface_hub import HfApi, snapshot_download
api = HfApi()
out = {}
for rid in ["Qwen/Qwen3-Embedding-0.6B", "ibm-granite/granite-embedding-small-english-r2", "nomic-ai/CodeRankEmbed"]:
    info = api.model_info(rid, files_metadata=True)
    size = sum((s.size or 0) for s in info.siblings)
    w = sum((s.size or 0) for s in info.siblings if s.rfilename.endswith((".safetensors", ".bin")) and "onnx" not in s.rfilename and "openvino" not in s.rfilename)
    out[rid] = dict(sha=info.sha, repo_bytes=size, weight_bytes=w, files=[s.rfilename for s in info.siblings])
    print(rid, info.sha, size, w, flush=True)
json.dump(out, open("models.json", "w"), indent=1)
for rid in ["Qwen/Qwen3-Embedding-0.6B", "ibm-granite/granite-embedding-small-english-r2", "nomic-ai/CodeRankEmbed"]:
    p = snapshot_download(rid, revision=out[rid]["sha"], allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.py", "*.md", "tokenizer*", "1_Pooling/*", "2_Normalize/*", "modules.json"], ignore_patterns=["onnx/*", "openvino/*"])
    tot = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(p) for f in fs)
    out[rid]["downloaded_bytes"] = tot
    out[rid]["path"] = p
    print(rid, "downloaded", tot, p, flush=True)
json.dump(out, open("models.json", "w"), indent=1)
