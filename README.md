# daily-brief

个人早晚摘要。由 Cursor 云端在北京时间 7:00 和 18:00 发到邮箱。失败后等 15 分钟再试一次。本机定时任务已停用，避免和云端各发一封。

每次都检查全部来源。没有新发布的栏目会写「本时段没有新内容」。周更来源只在出新文章的那一次出现。

文末有两段备注：

- **可转发**：标题和链接，不含正文。
- **仅自用**：SemiAnalysis 这类收费或禁止转载的来源。不要发到群、公众号或朋友圈。

## 准备

```powershell
copy .env.example .env
py -3 brief.py morning --dry-run
powershell -ExecutionPolicy Bypass -File scripts\install_tasks.ps1
```

`.env` 只留在这台电脑上。

邮件用授权码，不用邮箱登录密码。QQ 邮箱：`smtp.qq.com`，端口 `465`，`SMTP_SECURITY=ssl`。

钉钉：群里添加自定义机器人。安全设置选自定义关键词，填 `日报`。如果用了加签，把密钥填进 `DINGTALK_SECRET`。

标题和摘要都是中文在前、英文在后。翻译是机器翻译，专有名词以英文那一行为准。可转发那一节只有双语标题和链接，不含摘要正文。

## 时间

Cursor 云端：北京时间 7:00 早报，18:00 晚报，只发邮箱。本机的 8:20 和 22:20 任务已停用。

云端环境需要这些变量，名称和本机 `.env` 相同：`SMTP_HOST`、`SMTP_PORT`、`SMTP_SECURITY`、`SMTP_USER`、`SMTP_PASSWORD`、`MAIL_FROM`、`MAIL_TO`。不要把密码写进任务说明。

预览写在 `data/preview-morning.md` 和 `data/preview-evening.md`。正式推送的记录在 `logs/daily-brief.log`。

这台电脑上，劳工统计局、财政部、欧洲央行、IMF、DeepMind 和 FRED 的页面打不开或拒绝访问，所以没有放进默认列表。Hugging Face 和 Import AI 有时会超时，超时会出现在摘要末尾，不影响其他栏目。
