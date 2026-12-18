#!/usr/bin/env python3
"""给 ggml CPU 后端补上 LES 流式所需的 alloc-only buffer type 钩子。

背景
----
`llama_model` 的 MoE 专家张量在 `--moe-slot-bank` 模式下内容不由模型文件提供，
而是运行时用 preadv 写入 slot。这类张量必须落在「非设备默认」的 buffer type 上，
否则 `llama_model::load_tensors` 里 `is_default_buft` 分支会把它们整体包进模型文件
的 mmap 映射区，而映射是 MAP_PRIVATE，写不进去。

上游只在 Metal 后端实现了这个钩子
（`ggml_backend_dev_buffer_type_alloc_only`，见 ggml-metal.cpp），于是
`tc-mb/llama.cpp-omni` 的 LES 流式路径只能在 Apple 设备上跑，x86 CPU 上加载即报
`backend has no alloc-only buft`。

本补丁在 CPU 后端注册同名钩子，返回一个分配行为与默认 CPU buft 完全相同、但身份
不同的 buft（名字 `CPU_ALLOC_ONLY`），从而让 `is_default_buft` 判断落空。

幂等：已打过则跳过。保留原文件 CRLF。
"""

import sys
from pathlib import Path

CPU_CPP = Path(
    r"E:\AA_WP\forModelScope\AIHT2027-赛事资料\w1-recon\repos\llama.cpp-omni"
    r"\ggml\src\ggml-cpu\ggml-cpu.cpp"
)

MARK = b"ggml_backend_cpu_buft_alloc_only"

BUFT_CODE = b"""
// Buffer type for tensors whose content does NOT come from the model file but is
// written at runtime - the MoE expert slots filled by the LES reader with preadv.
//
// The allocator is the ordinary host one; only the identity differs, and that is the
// whole point: llama_model::load_tensors wraps the tensors sitting on the *device
// default* buft into the model file mapping (the `is_default_buft` check), and mapped
// memory (MAP_PRIVATE) cannot be written. See make_alloc_only_buft() in llama-model.cpp.
//
// Upstream only implemented this hook for Metal, which is why the LES streaming path
// used to be Apple-only.
static const char * ggml_backend_cpu_buft_alloc_only_get_name(ggml_backend_buffer_type_t buft) {
    return "CPU_ALLOC_ONLY";

    GGML_UNUSED(buft);
}

static ggml_backend_buffer_type_t ggml_backend_cpu_buft_alloc_only(size_t device) {
    static struct ggml_backend_buffer_type buft = [] {
        struct ggml_backend_buffer_type b = *ggml_backend_cpu_buffer_type();
        b.iface.get_name = ggml_backend_cpu_buft_alloc_only_get_name;
        return b;
    }();

    GGML_UNUSED(device);

    return &buft;
}
"""

ANCHOR_AFTER = (
    b"static ggml_backend_buffer_type_t ggml_backend_cpu_device_get_buffer_type"
    b"(ggml_backend_dev_t dev) {\r\n"
    b"    return ggml_backend_cpu_buffer_type();\r\n"
    b"\r\n"
    b"    GGML_UNUSED(dev);\r\n"
    b"}\r\n"
)

def crlf(block: bytes) -> bytes:
    """统一成 CRLF，避免脚本自身行尾影响匹配/写入结果。"""
    return block.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


PROC_BRANCH = crlf(b"""    if (strcmp(name, "ggml_backend_dev_buffer_type_alloc_only") == 0) {
        return (void *)ggml_backend_cpu_buft_alloc_only;
    }
""")

ANCHOR_PROC = crlf(b"""    if (strcmp(name, "ggml_backend_cpu_numa_init") == 0) {
""")

# ---------------------------------------------------------------------------
# libllama 侧：CPU-only 运行时也要能拿到 alloc-only buft
#
# `load_tensors` 只为 `devices`（GPU 列表）里的设备注册 alloc-only buft；纯 CPU 跑
# 时这个列表是空的，于是 map 里没有条目。而且 `dev_layer` 指向的 CPU buft 的 device
# 字段是 NULL（ggml-backend.cpp 的老 FIXME），查表时 key 也就对不上。
# ---------------------------------------------------------------------------

MODEL_CPP = CPU_CPP.parents[3] / "src" / "llama-model.cpp"

MARK_MODEL = b"LES CPU-ONLY FALLBACK"

ANCHOR_CPU_DEV = crlf(b"""    ggml_backend_dev_t cpu_dev = ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_CPU);
    if (cpu_dev == nullptr) {
        throw std::runtime_error(format("%s: no CPU backend found", __func__));
    }
""")

REGISTER_CPU = crlf(b"""
    // LES CPU-ONLY FALLBACK: the loop above only covers `devices` (the GPU list), which
    // is empty on a pure-CPU run, yet the MoE slot bank needs the hook there too.
    if (pimpl->alloc_only_buft.find(cpu_dev) == pimpl->alloc_only_buft.end()) {
        if (ggml_backend_buffer_type_t buft = make_alloc_only_buft(cpu_dev)) {
            pimpl->alloc_only_buft.emplace(cpu_dev, buft);
        }
    }
""")

ANCHOR_DEV = crlf(b"""    ggml_backend_dev_t dev = tn.bid == -1
        ? nullptr
        : ggml_backend_buft_get_device(pimpl->dev_layer.at(tn.bid).buft_list->front().second);
""")

DEV_FALLBACK = crlf(b"""    // LES CPU-ONLY FALLBACK: the CPU buft carries no device (see the FIXME in load_tensors).
    if (!dev) {
        dev = ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_CPU);
    }
""")


def patch_cpu_cpp(data: bytes) -> int:
    if data.count(ANCHOR_AFTER) != 1:
        print(f"cpu-alloc-only: anchor(function) found {data.count(ANCHOR_AFTER)} times")
        return 1
    if data.count(ANCHOR_PROC) != 1:
        print(f"cpu-alloc-only: anchor(proc) found {data.count(ANCHOR_PROC)} times")
        return 1
    return 0


def patch_model_cpp() -> int:
    data = MODEL_CPP.read_bytes()
    if MARK_MODEL in data:
        print("cpu-alloc-only: llama-model.cpp already applied")
        return 0
    if data.count(ANCHOR_CPU_DEV) != 1 or data.count(ANCHOR_DEV) != 2:
        print("cpu-alloc-only: llama-model.cpp anchors not as expected "
              f"({data.count(ANCHOR_CPU_DEV)}, {data.count(ANCHOR_DEV)})")
        return 1
    data = data.replace(ANCHOR_CPU_DEV, ANCHOR_CPU_DEV + REGISTER_CPU, 1)
    data = data.replace(ANCHOR_DEV, ANCHOR_DEV + DEV_FALLBACK, 2)
    MODEL_CPP.write_bytes(data)
    print(f"cpu-alloc-only: patched {MODEL_CPP}")
    return 0


def main() -> int:
    data = CPU_CPP.read_bytes()
    if MARK in data:
        print("cpu-alloc-only: ggml-cpu.cpp already applied, nothing to do")
    else:
        rc = patch_cpu_cpp(data)
        if rc:
            return rc
        block = ANCHOR_AFTER + crlf(BUFT_CODE).lstrip(b"\r\n") + b"\r\n"
        data = data.replace(ANCHOR_AFTER, block, 1)
        data = data.replace(ANCHOR_PROC, PROC_BRANCH + ANCHOR_PROC, 1)
        CPU_CPP.write_bytes(data)
        print(f"cpu-alloc-only: patched {CPU_CPP}")

    return patch_model_cpp()


if __name__ == "__main__":
    sys.exit(main())
