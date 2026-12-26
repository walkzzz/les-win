CI windows-latest 上的「判据-实现一致性」step 首跑即红：doc_gate_consistency.py 用 print 打中文，Windows 控制台默认 cp1252 → UnicodeEncodeError，进程 rc=1。
后果：判据门在 Linux 绿、在 Windows 红，双平台 CI 不能作为放行证据；且失败原因与「判据真的不一致」共用同一个退出码，属误把编码错误读成缺陷。
处置后证据：commit 5f7534f，双平台两 job 全绿（run 51920785922 之后的最新 run）。
