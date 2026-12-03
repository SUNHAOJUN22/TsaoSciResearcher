# Reproducibility capsule

A capsule is a deterministic ZIP containing a manifest and checksum-addressed project files. Two exports from the same project state and environment are byte-identical.

## Modes

- `metadata`: project state, evidence, claims, protocols, receipts and provenance; raw `data/`, `figures/` and `artifacts/` directories are excluded.
- `full`: all regular project files within size and count limits.

## Safety and integrity

The exporter rejects symbolic links, path escape, oversized files and unsafe output paths. Verification checks duplicate members, ZIP link modes, expanded-size bounds, every file hash, the tree digest and deterministic capsule ID.

Verification also binds the manifest's project identity, lifecycle state and timestamps
to the archived `project.yaml`, requires the project registries, and rechecks the
archived event chain and approval declarations using the live-project rules.
Event counts, chain head, registry count and receipt statistics must agree with
their archived source records. Recomputing the public capsule ID and file hashes
does not make conflicting summaries valid. The original files are read without
extracting the archive or changing its contents.

Registered handoffs must retain their project identity even before any execution
receipt exists. They must be present unless metadata mode explicitly excludes
their directory; a prepared handoff does not require an execution receipt.

Retained handoffs, input snapshots and output files must also match the size and
SHA-256 identities declared in their execution receipts. Handoff identity,
prepared status and declared input snapshots must agree across records. A file
cannot acquire a new identity merely by rebuilding the ZIP manifest. Missing
receipt payloads are rejected in full mode; metadata mode permits only omissions
under its explicitly excluded directory trees. Any payload actually retained in
either mode is checked against its receipt.

Receipt timestamps, duration, engine identity, status and output declarations use
the same metadata checks as live receipt verification, including its duration
tolerance and integer output-size requirement.

These checks establish consistency of retained declarations. They do not authenticate
the author, reviewer or engine, or independently repeat an experiment. In metadata
mode, receipt output counts describe the recorded export-time verification; raw
outputs and input snapshots under the excluded directories are not present for
independent byte verification. Use a full capsule when those bytes are needed.

验证同时核对归档中的项目身份、生命周期状态、时间、事件链、批准声明及回执统计。
保留的 handoff、输入快照和输出文件还必须匹配回执中的身份与摘要；重新封装 ZIP
不能消除两者之间的矛盾。metadata 模式仍省略原始数据与输入快照；
其中的输出计数来自保留的回执记录，不能当作对缺失字节的再次验证。

The ZIP and its `.sha256` sidecar must be outside the managed `.tsao-research/`
directory, for example `project-full.zip` beside that directory. Exporting inside
managed state is rejected even for a new path: it could replace project metadata,
research inputs or a registered handoff, and would feed generated output back into
later snapshots. Re-exporting to the same external ZIP remains supported and is
byte-identical when project state and environment have not changed.

Snapshot verification, file reads and publication hold the same project mutation
lock as handoff and receipt updates. Project writers must honor that lock; direct
filesystem edits that ignore it are outside this consistency guarantee. Both
output paths are checked before publication, including the sidecar's path components.

ZIP 及 `.sha256` 校验文件必须放在受管理的 `.tsao-research/` 目录之外，例如与该目录并列的
`project-full.zip`。目录内部的新路径同样会被拒绝，避免覆盖原件或将导出结果重新纳入快照。
外部路径允许重复导出；项目状态与环境不变时，归档字节保持一致。快照核验、读取与发布遵守
同一项目锁；直接绕过该锁修改文件不在此一致性保证内。

The capsule proves internal integrity and provenance. It does not prove that the scientific model, experiment or conclusion is correct.

ZIP and digest contents are prepared before publication. If digest replacement
fails, the exporter restores the previous ZIP under the project lock (or removes
the newly created ZIP). Backup creation requires hard-link support; failure leaves
existing outputs untouched. A failed rollback raises an integrity error and retains
the recovery directory. These two path replacements are not crash-atomic, and
readers must verify the digest after export completes. Writers bypassing the
project lock remain outside this guarantee.
Cleanup failures are logged with the retained path; they do not turn a successful
publication into a reported failure or mask the original publication exception.

ZIP 与摘要先暂存后发布；摘要替换失败时，在项目锁内恢复旧 ZIP，首次导出则移除新 ZIP。
备份要求文件系统支持硬链接，不支持时在修改输出前失败。回滚失败会保留恢复目录并报告完整性错误。
两次路径替换不构成进程崩溃下的原子事务，读取方仍须在导出完成后验证摘要。
临时文件清理失败会记录保留路径，不改变已经成功的发布状态，也不掩盖原始发布异常。
