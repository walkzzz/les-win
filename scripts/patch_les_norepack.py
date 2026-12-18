#!/usr/bin/env python
"""Keep CPU weight repacking off while the MoE slot bank is streaming.

Why
---
The streamed expert path preadv's a packed span straight into a slot, then runs mul_mv_id
over it.  With repacking enabled the SAME binary produces different text depending on the
cache width (cache 32 vs cache 48 diverge at token ~20 on MiniCPM5-15B-A2.5B), while with
repacking off every cache width, window width, prefetch depth, hit rate (0-91%) and n_ctx
(512-2048) agree character for character over 128-256 token generations.

Repacking is a pure speed optimisation here, so dropping it in streaming mode buys
reproducibility for free and makes LES comparable to the resident baseline under default
flags.

Idempotent: matches on the marker comment and rewrites only if absent.  Preserves CRLF.
"""
import io
import sys

TARGET = r"E:\AA_WP\forModelScope\AIHT2027-赛事资料\w1-recon\repos\llama.cpp-omni\src\llama-model.cpp"
MARK = "const bool les_streaming = params.moe_slot_bank > 0;"

OLD = (
    "    // build a list of buffer types for the CPU and GPU devices\r\n"
    "    pimpl->cpu_buft_list = make_cpu_buft_list(devices, params.use_extra_bufts, params.no_host);"
)

NEW = (
    "    // LES: keep CPU weight repacking OFF while the MoE slot bank is streaming.\r\n"
    "    //\r\n"
    "    // The streamed expert path preadv's a packed span straight into a slot and then\r\n"
    "    // runs mul_mv_id over it. With repacking enabled the same binary produces\r\n"
    "    // different text depending on the cache width (cache 32 vs cache 48 diverge at\r\n"
    "    // token ~20 on MiniCPM5-15B-A2.5B), while with repacking off every cache width,\r\n"
    "    // window width, prefetch depth, hit rate (0-91%) and n_ctx (512-2048) agree\r\n"
    "    // character for character over 128-256 token generations. Repacking is a speed\r\n"
    "    // optimisation only, so drop it rather than let it silently change the output of\r\n"
    "    // a run that has to be reproducible.\r\n"
    "    const bool les_streaming = params.moe_slot_bank > 0;\r\n"
    "    if (les_streaming && params.use_extra_bufts) {\r\n"
    "        LLAMA_LOG_INFO(\"%s: MoE slot bank is on, disabling CPU weight repacking \"\r\n"
    "                       \"(keeps the streamed path bit-identical to the resident baseline)\\n\",\r\n"
    "                       __func__);\r\n"
    "    }\r\n"
    "\r\n"
    "    // build a list of buffer types for the CPU and GPU devices\r\n"
    "    pimpl->cpu_buft_list = make_cpu_buft_list(devices, params.use_extra_bufts && !les_streaming, params.no_host);"
)


def main():
    s = io.open(TARGET, encoding="utf-8", newline="").read()
    if MARK in s:
        print("already patched, nothing to do")
        return 0
    n = s.count(OLD)
    if n != 1:
        print("anchor not found exactly once (found %d) -- file layout changed?" % n)
        return 1
    io.open(TARGET, "w", encoding="utf-8", newline="").write(s.replace(OLD, NEW))
    print("patched %s" % TARGET)
    return 0


if __name__ == "__main__":
    sys.exit(main())
