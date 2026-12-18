# Android 侧只做到"能编"，没有"能跑"——这是边界，不是结论

写清楚这一节，是为了防止后面有人把"交叉编译成功"误读成"端侧性能已验证"。

## 做到了什么

| 项 | 结果 |
| --- | --- |
| 工具链 | NDK `27.2.12479018`（另一套 `26.3.11579264` 也在机器上） |
| 目标 | `ANDROID_ABI=x86_64`、`ANDROID_PLATFORM=android-28` |
| 构建 | `ninja` **297/297** 通过，产出 `llama-cli`（6 728 B 启动器）+ `libllama.so`（44.0 MB）、
`libllama-common.so`（68.1 MB）、`libllama-cli-impl.so`（21.8 MB）、`libomni.so`（12.5 MB）、
`libggml{,-base,-cpu}.so`、`libmtmd.so` |
| 产物属性 | `ELF64` / `X86-64` / bionic（`NEEDED: libc.so, libdl.so, libm.so`），说明真链到了 Android libc 而不是 glibc |

**换了 API 级别才能过**：`ANDROID_PLATFORM=android-24` 会失败在
`common/../vendor/sheredom/subprocess.h`——它用了 `posix_spawn_file_actions_init/addclose/adddup2/destroy`，
那是 **API 28+** 才有的。所以本项目 Android 侧的下限是 android-28，别再试 24。

## 没做到什么，以及为什么

1. **没有 emulator。** `C:\Android\sdk\emulator` 是空目录，`system-images` 也没有任何镜像，
   `emulator -list-avds` 无从运行。要跑就得先 `sdkmanager` 拉 emulator + 系统镜像（~1.5 GB），
   还要宿主机开 WHPX/Hyper-V。
2. **就算装上模拟器也跑不动这个模型。** 模型是 9.1 GB（LES 版同样 9.1 GB），而模拟器默认内存 2~4 GB，
   和 `docs/linux-lowmem-regime.md` 里 cgroup 4 GiB 的情形一样——能"跑"，但读的是宿主文件系统的页缓存，
   **盘不是手机的盘**，测出来的数没有端侧意义。
3. 因此 Android 侧**不给任何吞吐数字**，只给"可移植性冒烟"这一条：换了 bionic 之后代码仍然编得过、
   链接关系正确。

## 复现（Linux/Windows 均可，需 NDK）

```bash
cmake -S . -B .tmp_build_android -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=$ANDROID_NDK/build/cmake/android.toolchain.cmake \
  -DANDROID_ABI=x86_64 -DANDROID_PLATFORM=android-28 \
  -DCMAKE_BUILD_TYPE=Release -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
ninja -C .tmp_build_android bin/llama-cli
```

产物目录 `D:\forLean\les-win\.tmp_build_android\bin\`（未入库，`.tmp_*` 已在 `.gitignore` 里）。

## HarmonyOS 侧

DevEco Studio 与 4 个已部署模拟器（`Pura 90`、`CPF_Pura90`、`Mate X7`、`MateBook Pro`、`MatePad Pro 13`）
在机器上，SDK 在 `%LOCALAPPDATA%\Huawei\Sdk`，但 **native 工具链（ohos-clang + CMake 交叉配置）完全没验证过**，
连"能不能编"都不知道。按 Android 的经验，先编过再说，跑仍然是同一个内存/带宽死结。
