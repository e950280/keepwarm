# keepwarm

[English](README.md) | 繁體中文 | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md)

讓你選定的 Claude Code session 保持在 prompt cache 裡，離開幾小時再回來，不必花錢整份重寫快取。

在你自己電腦上執行的小網頁，支援六種語言。非官方工具，與 Anthropic 無關。

![註冊清單與成本折線圖（虛構的示範資料）](docs/screenshot.zh-TW.png)

## 需要什麼

- Python 3.9 以上，不需要安裝任何套件
- 已登入的 Claude Code，而且主對話用的是 1 小時快取（訂閱方案額度內的預設值）
- Linux。macOS 應該能手動執行，但沒有測過；Windows 沒有測過

## 使用

```bash
git clone https://github.com/e950280/keepwarm.git
cd keepwarm
python3 keepwarm.py          # 啟動，預設 port 8787
python3 keepwarm.py --url    # 另開終端機，印出你的私人網址
./install.sh                 # Linux：裝成開機自動啟動的 systemd 使用者服務
```

1. 在「選 session 註冊」選一個，設定最多保溫幾小時。
2. 按右上角「啟動服務」。沒按之前不會送出任何 ping。
3. 按「測試 ping」可以立刻確認能不能命中快取。

私人網址在每個瀏覽器打開一次就好，之後直接開 http://127.0.0.1:8787。金鑰存在 `secret` 檔，只有你的帳號能讀，請勿分享；要換金鑰就刪掉它並重新啟動。

網頁只在 `127.0.0.1` 開放。要從別台電腦看：`ssh -L 8787:localhost:8787 <主機>`。

## 怎麼運作

- 距離上次請求**開始** 55 分鐘時，執行 `claude -p --resume <id> --fork-session --no-session-persistence`，只請模型回「OK」。讀到快取就會重新計時一小時，原本的對話不會被改動。
- 你一回來用那個 session，計時和時數上限就重新開始。
- 快取已經過期就不 ping，因為那會整份重寫。
- 遇到以下情況會停下來：到達時數上限、ping 沒有命中、連續失敗 3 次、快取變成 5 分鐘。

## 什麼時候划算

以 API 牌價、150k context 計算：

| 模型 | 1 小時寫入是讀取的幾倍 | 打平點 | 預設上限 |
|---|---|---|---|
| Fable 5.1, 5.2 | 80 | 約 63 小時 | 24 小時 |
| Opus, Sonnet 5.5, 5.6 | 40 | 約 31 小時 | 18 小時 |
| Opus 5, 4.8, Sonnet 5, Haiku 5.5 | 20 | 約 16 小時 | 4 小時 |

離開不到 1 小時不需要它，離開好幾天則會虧錢。預設上限是用作者 12 週內約 200 次離開紀錄模擬的，同一份紀錄裡，最好的情況也只省下主對話總成本的 6% 左右。

## 請先知道

- **每次 ping 都會用掉你的用量。** 官方沒有公布訂閱額度怎麼折算快取讀寫，上表不能直接當成省下的額度。
- 價格寫在 `keepwarm.py` 的 `MODELS`，日期是 2026 年 12 月。價格改了或有新模型時要自己更新；不認得的模型不會 ping。
- 它讀取 `~/.claude` 裡的對話紀錄，這是 Claude Code 的內部格式，可能會改。
- ping 是一次真正的 `claude -p`，你設定的 hooks 和 MCP server 可能會跟著啟動。ping 期間所有工具都會被擋下；模型如果想用工具，那個 session 會停止保溫。例外：公司統一管理的設定如果停用了 hooks，這道阻擋會失效，只剩權限設定把關。
- 多人共用的電腦要留意：keepwarm 沒在執行時，其他使用者可以佔用同一個 port，用假頁面取得瀏覽器裡的金鑰。建議裝成常駐服務；懷疑外洩就換金鑰。
- 請自行確認用法符合 Anthropic 的條款。訂閱方案的額度以一般個人使用為前提。

## 測試

```bash
python3 -B test_keepwarm.py   # 用假的 claude，不連網路、不花用量
```

## 授權

MIT。 `base.css` 和 `tokens.css` 由 [Hallmark](licenses/hallmark-MIT.txt)（MIT）產生後修改。
