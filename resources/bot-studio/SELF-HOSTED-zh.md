# 自有云服务配置

Bots、原生 Agent 终端和工作流使用本机服务。云功能沿用 Orca 的协议。准备好兼容服务后，在 Windows 用户环境变量中填写对应值，完全退出 Orca861 后重新启动。

| 环境变量 | 服务 |
| --- | --- |
| `ORCA_CLOUD_API_URL` | 云账号 API 的 HTTPS 地址。客户端在该地址请求 `/v1/desktop/auth/*` 等接口 |
| `ORCA_CLOUD_CLIENT_ID` | 在自己的身份服务登记的桌面 OAuth 客户端 ID，与上项配套 |
| `ORCA_RELAY_URL` | 移动会话中继的 HTTPS 源地址。配置账号后，缺省使用云账号 API 的源地址 |
| `ORCA_CONNECTOR_URL` | 连接器服务的 HTTPS 源地址 |
| `ORCA_PUSH_GATEWAY_URL` | 移动推送网关的 HTTPS 源地址 |
| `ORCA_ARTIFACTS_API_URL` | 作品和 Skill 分享服务的 HTTPS 源地址 |
| `ORCA_FEEDBACK_URL` | 接收反馈和用户提交的崩溃报告的完整 HTTPS 路径 |
| `ORCA_PUBLIC_SITE_URL` | 公共站点的 HTTPS 源地址，提供插件统计、插件撤销列表、版本说明和更新提示数据 |

“源地址”形如 `https://share.example.com`。Skill 可用分享 ID 或 `orca://skills/share/<id>` 导入。公网自定义 HTTPS 分享页可展示该深链。插件撤销数据采用上游 `/plugins/kill-list.json` 格式，已缓存的撤销记录在离线时继续生效；新安装没有缓存，需要配置公共站点才能下载撤销记录。

这些变量用于 Orca861 桌面云功能。Codex、Claude Code、OpenCode、ZCode 各自的模型地址与账号凭据在对应 Bot 的专属 Profile 中配置。
