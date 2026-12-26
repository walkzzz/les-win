现象：CI 新增「证据清单自校验」首跑双平台 FAILED，30+/564 条，看起来像 evidence 被篡改。
根因：AC-8 的命令是 `sha256sum -c CHECKSUMS.txt`，清单按本地工作区（core.autocrlf=true → CRLF）生成，而 CI checkout 是 LF，文本文件哈希必然不同。
处置：新脚本 scripts/evidence_checksums.py 按 git blob 算哈希（--write 重建、默认校验、--selftest 造「内容被改」「幽灵条目」两反例）；CI 两步；AC-8 口径改写并注明别再拿 sha256sum -c。
证据：本地 564 文件一致；CI afb355e 双平台 10 步全绿。