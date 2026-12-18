"""Dump the pieces of a GGUF file that matter for LES packing.

Usage:
    python inspect_gguf.py <model.gguf>

Prints arch, key metadata, the les.moe.* entries if present, and per-layer
expert tensor families with their quant types and byte sizes. Read-only.
"""
import sys
import os
import re
from collections import OrderedDict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "repos", "llama.cpp-omni", "gguf-py"))
import gguf  # noqa: E402


def main(path):
    reader = gguf.GGUFReader(path)
    print("file      :", path)
    print("size      : %.2f GiB" % (os.path.getsize(path) / 2**30))
    print("version   :", reader.fields.get("general.version"))
    print("alignment :", int(reader.fields["general.alignment"].contents()) if "general.alignment" in reader.fields else 32)

    keys = sorted(reader.fields.keys())
    print("\n-- metadata keys (%d) --" % len(keys))
    for k in keys:
        if k.startswith("GGUF.") or k == "general.alignment":
            continue
        print("  ", k)

    les = [k for k in keys if k.startswith("les.")]
    print("\n-- les.moe.* --")
    print("   none (standard GGUF, needs `convert_les_gguf.py pack`)" if not les else "")
    for k in les:
        f = reader.fields[k]
        val = f.contents()
        if isinstance(val, bytes):
            val = val.decode("utf-8", "replace")
        print("  ", k, "=", str(val)[:400])

    arch = reader.get_field("general.architecture").contents()
    print("\narch      :", arch)
    for k in ("expert_count", "expert_used_count", "block_count", "embedding_length",
              "expert_feed_forward_length", "feed_forward_length"):
        fk = "%s.%s" % (arch, k)
        if fk in reader.fields:
            print("   %-28s %s" % (k, reader.fields[fk].contents()))

    fam = OrderedDict()
    for t in reader.tensors:
        m = re.match(r"blk\.(\d+)\.(ffn_gate_exps|ffn_up_exps|ffn_down_exps)\.weight$", t.name)
        if m:
            layer = int(m.group(1))
            fam.setdefault(layer, []).append((m.group(2), t.tensor_type.name, t.n_bytes, t.shape))
    print("\n-- routed expert layers : %d --" % len(fam))
    for layer, items in list(fam.items())[:3]:
        print("   blk.%d" % layer, [(n, ty, "%.2f MiB" % (nb / 2**20), list(sh)) for n, ty, nb, sh in items])
    if fam:
        total = sum(nb for items in fam.values() for _, _, nb, _ in items)
        per_expert = sum(nb for _, _, nb, _ in next(iter(fam.values())))
        print("   expert bytes total : %.2f GiB" % (total / 2**30))
        print("   bytes per expert   : %d (stride %% 32 = %d)" % (per_expert, per_expert % 32))

    packed = [t.name for t in reader.tensors if "moe_exps_packed" in t.name]
    print("\n-- carrier tensors --")
    print("   ", packed[:3] if packed else "none")

    if "--json" in sys.argv and fam:
        import json
        per_layer = {str(layer): sum(nb for _, _, nb, _ in items) // int(reader.fields["%s.expert_count" % arch].contents())
                     for layer, items in fam.items()}
        out = {"arch": arch, "n_expert": int(reader.fields["%s.expert_count" % arch].contents()),
               "bytes_per_expert_per_layer": per_layer}
        dst = sys.argv[sys.argv.index("--json") + 1]
        with open(dst, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
        print("\nbytes/expert json ->", dst)


if __name__ == "__main__":
    main(sys.argv[1])
