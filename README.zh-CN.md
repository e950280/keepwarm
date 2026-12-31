# keepwarm

[English](README.md) | [繁體中文](README.zh-TW.md) | 简体中文 | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md)

让你选定的 Claude Code session 保持在 prompt cache 里，离开几小时再回来，不必花钱整份重写缓存。

在你自己电脑上运行的小网页，支持六种语言。非官方工具，与 Anthropic 无关。

![注册列表与成本折线图（虚构的演示数据）](docs/screenshot.zh-CN.png)

## 需要什么

- Python 3.9 以上，不需要安装任何包
- 已登录的 Claude Code，而且主对话用的是 1 小时缓存（订阅方案额度内的默认值）
- Linux。macOS 应该能手动运行，但没有测过；Windows 没有测过

## 使用

```bash
git clone https://github.com/e950280/keepwarm.git
cd keepwarm
python3 keepwarm.py          # 启动，默认端口 8787
python3 keepwarm.py --url    # 另开终端，输出你的私人网址
./install.sh                 # Linux：装成开机自动启动的 systemd 用户服务
```

1. 在“选 session 注册”选一个，设置最多保温几小时。
2. 点右上角“启动服务”。没点之前不会发出任何 ping。
3. 点“测试 ping”可以立刻确认能不能命中缓存。

私人网址在每个浏览器打开一次就好，之后直接开 http://127.0.0.1:8787。密钥存在 `secret` 文件，只有你的账号能读，请勿分享；要换密钥就删掉它并重新启动。

网页只在 `127.0.0.1` 开放。要从别的电脑看：`ssh -L 8787:localhost:8787 <主机>`。

## 怎么工作

- 距离上次请求**开始** 55 分钟时，运行 `claude -p --resume <id> --fork-session --no-session-persistence`，只请模型回“OK”。读到缓存就会重新计时一小时，原来的对话不会被改动。
- 你一回来用那个 session，计时和小时上限就重新开始。
- 缓存已经过期就不 ping，因为那会整份重写。
- 遇到以下情况会停下来：到达小时上限、ping 没有命中、连续失败 3 次、缓存变成 5 分钟。

## 什么时候划算

按 API 标价、150k context 计算：

| 模型 | 1 小时写入是读取的几倍 | 盈亏平衡点 | 默认上限 |
|---|---|---|---|
| Fable 5.1, 5.2 | 80 | 约 63 小时 | 24 小时 |
| Opus, Sonnet 5.5, 5.6 | 40 | 约 31 小时 | 18 小时 |
| Opus 5, 4.8, Sonnet 5, Haiku 5.5 | 20 | 约 16 小时 | 4 小时 |

离开不到 1 小时不需要它，离开好几天则会亏钱。默认上限是用作者 12 周内约 200 次离开记录模拟的，同一份记录里，最好的情况也只省下主对话总成本的 6% 左右。

## 请先了解

- **每次 ping 都会用掉你的用量。** 官方没有公布订阅额度怎么折算缓存读写，上表不能直接当成省下的额度。
- 价格写在 `keepwarm.py` 的 `MODELS`，日期是 2026 年 12 月。价格变了或有新模型时要自己更新；不认识的模型不会 ping。
- 它读取 `~/.claude` 里的对话记录，这是 Claude Code 的内部格式，可能会变。
- ping 是一次真正的 `claude -p`，你设置的 hooks 和 MCP server 可能会跟着启动。ping 期间所有工具都会被挡下；模型如果想用工具，那个 session 会停止保温。例外：公司统一管理的设置如果停用了 hooks，这道阻挡会失效，只剩权限设置把关。
- 多人共用的电脑要留意：keepwarm 没在运行时，其他用户可以占用同一个端口，用假页面取得浏览器里的密钥。建议装成常驻服务；怀疑泄露就换密钥。
- 请自行确认用法符合 Anthropic 的条款。订阅方案的额度以普通个人使用为前提。

## 测试

```bash
python3 -B test_keepwarm.py   # 用假的 claude，不联网、不花用量
```

## 许可证

MIT。 `base.css` 和 `tokens.css` 由 [Hallmark](licenses/hallmark-MIT.txt)（MIT）生成后修改。
