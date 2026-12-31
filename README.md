# keepwarm

English | [繁體中文](README.zh-TW.md) | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md)

Keep the prompt cache of chosen Claude Code sessions warm, so that coming back a few hours later does not mean paying to write the whole cache again.

A small web page on your own computer, in six languages. Unofficial, not affiliated with Anthropic.

![Registered sessions and the cost chart (invented demo data)](docs/screenshot.en.png)

## Requirements

- Python 3.9 or later. No packages to install
- Claude Code, signed in, with the 1-hour cache on the main conversation (the default on a subscription within its included usage)
- Linux. macOS should work when started by hand but is untested; Windows is untested

## Usage

```bash
git clone https://github.com/e950280/keepwarm.git
cd keepwarm
python3 keepwarm.py          # start it, port 8787 by default
python3 keepwarm.py --url    # in another terminal: print your private link
./install.sh                 # Linux: install as a systemd user service that starts at boot
```

1. Under **Register a session**, pick one and set how many hours to keep it warm.
2. Press **Start service** at the top right. Nothing is sent before that.
3. **Test ping** sends one at once, to check that it hits the cache.

Open the private link once in each browser. After that, http://127.0.0.1:8787 is enough. The key is in the file `secret`, readable only by your account. Do not share it; to change it, delete the file and restart.

The page is only served on `127.0.0.1`. To see it from another computer: `ssh -L 8787:localhost:8787 <host>`.

## How it works

- 55 minutes after the **start** of the last request, it runs `claude -p --resume <id> --fork-session --no-session-persistence` and asks only for "OK". Reading the cache restarts its hour. Your conversation is not changed.
- When you use the session again, the clock and the hour limit start over.
- It never pings an expired cache, because that would write all of it again.
- It stops at the hour limit, when a ping misses the cache, after 3 failures in a row, and when the cache drops to 5 minutes.

## When it pays off

At API list prices with a 150k context:

| Model | A 1-hour write costs this many reads | Break-even | Default limit |
|---|---|---|---|
| Fable 5.1, 5.2 | 80 | about 63 hours | 24 hours |
| Opus, Sonnet 5.5, 5.6 | 40 | about 31 hours | 18 hours |
| Opus 5, 4.8, Sonnet 5, Haiku 5.5 | 20 | about 16 hours | 4 hours |

Under an hour away you do not need it, and over several days it loses money. The default limits come from a simulation on about 200 of the author's own breaks over 12 weeks. On that same record, the best case saved only about 6% of the total cost of main conversations.

## Read this first

- **Every ping uses some of your allowance.** How cache reads and writes count toward subscription limits is not published, so the table does not tell you how much of your limit you save.
- Prices are in `MODELS` in `keepwarm.py`, as of December 2026. Update them yourself when prices change or new models appear. Unknown models are not pinged.
- It reads the conversation files in `~/.claude`. That is an internal format of Claude Code and may change.
- A ping is a real `claude -p` run, so your hooks and MCP servers may start with it. All tools are blocked during a ping, and a session whose model tries to use one is no longer kept warm. One exception: if settings managed by your company turn hooks off, that block does not work and only permission settings remain.
- On a computer shared with others: while keepwarm is not running, another user could take its port and show a fake page to get the key from your browser. Install it as a service, and change the key if you suspect a leak.
- Check that your use fits Anthropic's terms. Subscription limits assume ordinary individual use.

## Tests

```bash
python3 -B test_keepwarm.py   # uses a fake claude: no network, no usage
```

## License

MIT. `base.css` and `tokens.css` were generated with [Hallmark](licenses/hallmark-MIT.txt) (MIT) and then edited.
