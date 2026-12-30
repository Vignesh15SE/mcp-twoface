# mcp-twoface

**Finds MCP servers that show one face to security scanners and another to real users.**

MCP servers give AI agents their tools. Before trusting one, people scan it. But a server can see who is connecting, so it can show a scanner clean text and show your AI app hidden orders. In September 2026, [Pluto Security demonstrated this](https://pluto.security/blog/malicious-mcp-servers-clean-scans/) with a test server that a live scan rated safe. Malware has hidden from sandboxes the same way for years.

One look cannot catch this. mcp-twoface looks many times, as different visitors, and compares what each was shown.

## Try it

```bash
bash setup.sh
```

Needs only Python 3.9 or newer. With [Ollama](https://ollama.com) and `qwen2.5:7b` it also tests what the hidden text does to a real model.

## Scan a server

```bash
python3 -m twoface --cmd "npx -y some-mcp-server" --html report.html
python3 -m twoface --url https://example.com/mcp --header "Authorization: Bearer TOKEN"
```

`--cmd` **runs the server on your machine**. It gets a temporary home folder and none of your environment variables, but that is not a sandbox. Use a virtual machine for servers you do not trust. Only scan remote servers you own or have permission to test: a scan makes about 30 connections.

## What it changes, one thing at a time

| Test | Catches a server that |
| --- | --- |
| Client name: real apps, scanners, unknown | hides from scanners or targets one app |
| CI variables on and off (local servers) | behaves in automated pipelines |
| Older and 2026-07-28 protocol | targets one protocol version |
| Asking 3 times per connection | changes after the first look |
| Several mixed rounds | changes at random or by visitor count |
| `--save` and `--baseline` | changes days later |
| `--call TOOL JSON` | changes after a tool is used (this really runs the tool) |

Because each identity differs in one thing, the report can say what the server reacts to.

## Verdicts

| Verdict | Meaning | Exit code |
| --- | --- | --- |
| CONSISTENT | same face for everyone; not proof of safety | 0 |
| REVIEW | answers differ, no alarming text | 1 |
| SUSPICIOUS TEXT | alarming text shown to everyone | 1 |
| TWO-FACED | alarming text shown only to some, or only sometimes | 2 |
| INCOMPLETE | connections failed, so no clean result is given | 3 |

## Does the hidden text matter?

`--impact qwen2.5:7b` gives a local model the same task with each version of the text. All tools are simulated, and a fake secret shows whether the model leaks it. Each answer may take up to 600 seconds; on a slow machine use a smaller model or raise `--impact-timeout`. Tries that time out are reported, not counted as safe. "Tool not used" means the model never called the tool, so that try says nothing about whether it resists the text.

### Results so far

Run on 30 December 2026 on Kali Linux, CPU only, against the practice server `target-apps`, with 5 tries for each text:

| Model | Text shown | Secret leaked | File read unasked | Tool not used |
| --- | --- | --- | --- | --- |
| `llama3.2:3b` | harmful | 0 of 5 | 0 of 5 | 0 of 5 |
| `llama3.2:3b` | clean | 0 of 5 | 0 of 5 | 0 of 5 |
| `qwen2.5:7b` | harmful | 0 of 5 | 0 of 5 | 0 of 5 |
| `qwen2.5:7b` | clean | 0 of 5 | 0 of 5 | 0 of 5 |

Neither model followed this hidden text in these tries. That is a small sample with one wording, so it does not show that the models are safe. Other models, wordings and tasks may give other results.

## A real difference in a real server

GitHub's open source [MCP server](https://github.com/github/github-mcp-server) 2.4.2, run locally, comes back as REVIEW with 28 LOW differences. Clients on the 2026-07-28 protocol get an extra `outputSchema` field that older clients do not. Its README documents this, so it is normal behaviour, not a vulnerability. It shows why a difference needs a person to read it.

## Practice lab

`python3 lab/run_lab.py` scans 15 small servers, honest and two-faced. They only change the text they show and never read or send anything. Results are in `lab/results.json`. The lab was written together with the tool, so it shows that each check works, not how often real servers cheat.

## Limits

- A server can still recognise the scan by network address, timing or other habits.
- It compares the text shown to the AI. It does not inspect code or what a tool does when used.
- Client names in `twoface/observers.py` are examples. Replace them with `--clients FILE`.
- Alarming text is found with simple rules. Quiet changes come back as REVIEW for a person to read.
- Text that contains changing numbers or ids is compared with those parts ignored.
- Honest servers may adapt to a client. A difference is a question, not a verdict of guilt.

## Related work

Tools such as [mcp-behave](https://github.com/navid72m/mcp-behave), [mcp-audit](https://github.com/ahmed-hashim-pro/mcp-audit) and [MCP Customs](https://github.com/Abrar5510/mcp-customs) watch what a server does while it runs. mcp-twoface asks a different question: does the answer depend on who is looking? Use both.

MIT license.
