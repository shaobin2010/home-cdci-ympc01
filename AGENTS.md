# Home Repo

本仓库是 agent 的统一会话起点。共享 skill、术语表和跨仓导航放在这里；业务代码保留在各子仓库。

## Other Repos
- cdciapi: cdciapi. Clone from git@10.1.1.101:sw_rd/HostSoftware/cdciapi.git if missing.
- ympc_firmware: ympc_firmware. Clone from git@10.1.1.101:sw_rd/tools/ympc/ympc_firmware.git if missing.

## Shared skills
Real skills 位于 `.agents/skills/`，是唯一可编辑副本。Linked skills 位于 `.claude/skills/`、`.workbuddy/skills/`、`.codebuddy/skills/`，均指向 Real skills；不要直接编辑这些目录。若当前 harness 没有自动列出技能，先读取对应的 `SKILL.md` 再执行任务。

## Conventions
- 只修改 Real skills 中的技能文件。
- 不读取、不提交 `.env` 等密钥文件。
- 远端与推送由用户决定。
