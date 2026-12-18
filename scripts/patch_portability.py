"""Apply the W1 portability patches to llama.cpp-omni (GCC + Windows).

Two failures block a non-Apple build:

1. src/llama-moe-slot.cpp uses `struct iovec` and `preadv` with no POSIX headers on
   Windows, so the TU does not compile with MinGW, and the _WIN32 branch of
   readv_span() reads only the first iovec segment.
2. src/llama-model-loader.cpp has an explicit instantiation that GCC rejects as a
   duplicate (clang/MSVC accept it); no other TU uses that specialization.

Idempotent: re-running does nothing.
"""
import io
import os
import sys

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "repos", "llama.cpp-omni")


def patch(path, old, new, marker):
    # The checkout has CRLF on Windows: match on LF-normalised text, then restore the
    # file's original line endings so the diff stays honest.
    with io.open(path, "rb") as f:
        raw = f.read()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8").replace("\r\n", "\n")
    if marker in src:
        print("  [skip] already patched:", os.path.basename(path))
        return
    if old not in src:
        raise SystemExit("  [FAIL] anchor not found in %s" % path)
    out = src.replace(old, new, 1)
    if crlf:
        out = out.replace("\n", "\r\n")
    with io.open(path, "wb") as f:
        f.write(out.encode("utf-8"))
    print("  [ok]   patched:", os.path.basename(path), "(crlf)" if crlf else "(lf)")


# ── 1. iovec shim + correct Windows read path ────────────────────────────────────
slot_cpp = os.path.join(REPO, "src", "llama-moe-slot.cpp")

patch(slot_cpp, """#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#else""", """#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
// MinGW/MSVC ship neither <sys/uio.h> nor `struct iovec`. The LES read path only needs the
// base/len pair, so the POSIX layout is redeclared here and readv_span() serves the segments
// with sequential reads instead of preadv().
struct iovec {
    void * iov_base;
    size_t iov_len;
};
#else""", "MinGW/MSVC ship neither")

patch(slot_cpp, """#ifdef _WIN32
            std::lock_guard<std::mutex> lock(io_mutex);
            if (_lseeki64(fd, (int64_t) (offset + done), SEEK_SET) < 0) {
                throw std::runtime_error("failed to seek MoE experts");
            }
            const ssize_t result = _read(fd, cur[0].iov_base, (unsigned int) cur[0].iov_len);
#else""", """#ifdef _WIN32
            // No preadv on Windows: serve the remaining segments one by one. The accounting
            // above already counted the whole span, so the byte totals stay comparable with
            // the POSIX path (one syscall per segment instead of one per span, as on macOS).
            const size_t seg_total = total - done;
            size_t seg_done = 0;
            ssize_t result = 0;
            {
                std::lock_guard<std::mutex> lock(io_mutex);
                while (seg_done < seg_total) {
                    for (int k = 0; k < cn; ++k) {
                        uint8_t * p = (uint8_t *) cur[k].iov_base;
                        size_t left = cur[k].iov_len;
                        while (left > 0) {
                            if (_lseeki64(fd, (int64_t) (offset + done + seg_done), SEEK_SET) < 0) {
                                throw std::runtime_error("failed to seek MoE experts");
                            }
                            const unsigned chunk = (unsigned) (left < (1u << 30) ? left : (1u << 30));
                            const int got = _read(fd, p, chunk);
                            if (got <= 0) {
                                throw std::runtime_error(format(
                                    "failed to read MoE experts at offset %zu", offset + done + seg_done));
                            }
                            p += got;
                            seg_done += (size_t) got;
                            left -= (size_t) got;
                        }
                    }
                }
            }
            result = (ssize_t) seg_done;
#else""", "No preadv on Windows")

# ── 2. GCC rejects this explicit instantiation as a duplicate ────────────────────
loader_cpp = os.path.join(REPO, "src", "llama-model-loader.cpp")

patch(loader_cpp, """    template bool llama_model_loader::get_key_or_arr<std::array<uint32_t, 512>>(enum llm_kv kid, std::array<uint32_t, 512> & result, uint32_t n, bool required);""",
      """#if !defined(__GNUC__) || defined(__clang__)
    // GCC reports this as a duplicate explicit instantiation (the specialization is already
    // instantiated earlier in this TU); clang and MSVC accept it. Nothing else in the tree
    // calls this specialization, so skipping it under GCC is behaviour-neutral.
    template bool llama_model_loader::get_key_or_arr<std::array<uint32_t, 512>>(enum llm_kv kid, std::array<uint32_t, 512> & result, uint32_t n, bool required);
#endif""", "GCC reports this as a duplicate")

# ── 3. omni/omni.h redeclares pid_t on MinGW, which already has it ───────────────
omni_h = os.path.join(REPO, "tools", "omni", "omni.h")

patch(omni_h, """// Windows compatibility: pid_t is not defined on MSVC
#ifdef _WIN32
    typedef int pid_t;
#endif""", """// Windows compatibility: pid_t is not defined on MSVC
// MinGW reaches sys/types.h through <thread> first, so only define it when the CRT
// has not already done so.
#if defined(_WIN32) && !defined(_PID_T_)
    typedef int pid_t;
#endif""", "only define it when the CRT")

print("done")
