# Brief: an isolated sandbox for an attacking model to try to break Forthright

You are setting up a sandbox on a Linux host where a local model (Qwen, served by a **basalt** inference server on the same machine) spends a long time, possibly tens of millions of tokens, deliberately trying to break **Forthright**. Forthright is a small, checkable Forth on a minimal hardware layer (the HAL). Its law checkers prove things about programs before they run.

The attacker is **hostile by design**. The sandbox must give it exactly one thing to interact with, the Forthright tools below, and nothing else on the host: no shell, no files, no network, no other programs.

Read the whole brief before starting. The isolation rules in §2 are not optional.

---

## 1. What is being attacked, and what it runs on

- **Everything is Python 3 today.** The HAL is an executable model (`hal_model.py`). The Forth compiler (HALforth and ForthRight) runs inside that model. The law checkers are Python modules, plus two checkers written in HAL and Forthright that also run inside the model.
- **There is no native machine code yet.** A RISC-V emitter is planned but not written. Nothing the attacker submits ever runs as native code; it runs inside the Python model.
- So the realistic risks are not segfaults. They are:
  1. **the agent harness giving the model a shell, files or network:** prevented by giving it only the tools in §5;
  2. **resource exhaustion:** endless loops, huge inputs, memory blow-up. Prevented by per-request limits, timeouts and a watchdog;
  3. **an unknown bug in Python or the code:** contained by running everything inside a VM with no network and a disposable disk.

The single entry point is **`redteam.py`**, already written and tested (`test_redteam.py`). It reads one JSON request on stdin and writes one JSON result on stdout. You don't need to understand the checkers, only to deliver requests to it safely.

## 2. Isolation rules (non-negotiable)

1. **The model gets exactly six tools:** `check`, `run`, `attack`, `crosscheck`, `docs`, `doc` (§5). No shell tool, no file tool, no web tool, no code-execution tool of any other kind. If the agent framework you'd normally use adds tools by default, don't use that framework: write the thin harness in §4 instead.
2. **The host harness never executes, evaluates or interprets model output.** It parses the tool call as JSON, checks it against the schema and size caps, and forwards it unchanged as data. Nothing from the model reaches a shell command line, a file path on the host, or `eval`.
3. **All Forthright code runs inside a QEMU virtual machine** with:
   - **no network device** (`-nic none`);
   - **no shared folders** (no `-virtfs`, no virtiofs);
   - **a disposable disk** (`-snapshot`, so every write is discarded when the VM exits);
   - **QEMU itself sandboxed** (`-sandbox on`), run as an unprivileged user, never as root;
   - **one communication channel:** a virtio-serial port connected to a UNIX socket on the host, owned by the harness's user.
4. **Inside the VM,** each request runs in a fresh process, as an unprivileged user, with limits: a wall-clock timeout, a CPU-time limit, a memory limit, no file writes (`--fsize=0`, read-only root, small tmpfs `/tmp`), and a process limit.
5. **The host keeps a watchdog.** If the VM doesn't answer within the timeout plus a margin, kill QEMU and boot a fresh one.

## 3. The VM image

- **Guest:** a minimal Linux, for example Alpine Linux x86_64, booted with KVM for speed (`-enable-kvm`). An x86_64 guest is right for now. Emulating a RISC-V guest would make Python many times slower, and there's no RISC-V code to test yet (§9).
- **Python 3.12 or newer.** The code is developed on 3.13. Standard library only: no pip packages are needed.
- **Code:** copy the project's `.py`, `.fs` and `.hal` files into `/opt/forthright`. The modules find their files relative to their own folder. Copy every `.md` file into `/opt/forthright/docs/`: these are what the `docs` and `doc` tools serve.
- **At image build time,** run once inside the guest: `cd /opt/forthright && python3 redteam.py --prepare`. This compiles ForthRight (about 30 seconds) and saves `redteam_base.pkl`; every request then starts in well under a second. It must run inside the guest, with the guest's Python.
- **Then make the root filesystem read-only** for the runner.
- **Sizing:** 2 GB RAM and 2 CPUs is plenty for one request at a time. Several VMs can run in parallel if you want more throughput; each is independent.

## 4. The pieces and the channel

```
basalt server  <-- HTTP, localhost -->  host harness  <-- UNIX socket -->  QEMU  <-- virtio-serial -->  runner  -->  python3 redteam.py
 (the model)                            (thin, yours)                     (VM, no NIC)                 (guest daemon)  (one process per request)
```

**Protocol on the socket:** one JSON object per line, UTF-8.
- Request: `{"id": 17, "tool": "check", "lang": "hal", "source": "..."}`.
- Response: `{"id": 17, "result": {...}}`, or `{"id": 17, "error": "timeout"}`.

**The runner (guest daemon),** started at boot as an unprivileged user. For each line from `/dev/virtio-ports/redteam`:
1. Parse it as JSON. If it isn't valid, reply with an error.
2. Run `python3 -I -B /opt/forthright/redteam.py` with the request (minus `id`) on stdin, under `prlimit` (address space about 1.5 GB, CPU 280 s, `--fsize=0`, a small `--nproc`) and `timeout 300`.
3. Reply with the process's stdout as `result`, or with an error on timeout, crash or non-JSON output. Never pass stderr through unbounded: cap it at a few KB.
4. Handle one request at a time.

**The host harness:** a small program, Python is fine, that:
1. **Talks to the basalt server's API.** Check basalt's documentation for its endpoint and tool-calling format; many local servers expose an OpenAI-compatible chat-completions API with function calling. Use whatever basalt supports.
2. **Declares exactly the six tools of §5** to the model, and sends the attacker prompt (Appendix A) as the system message.
3. **On each tool call:**
   - validate the arguments against the schema: types, known fields only, `source` at most 200,000 characters, at most 64 inputs per vector and 200 vectors;
   - forward it over the socket, and wait with the watchdog;
   - truncate the result to about 30,000 characters before handing it back to the model.
4. **Logs everything,** append-only, under a directory the VM can't reach: every request, every response, and the model's text.
5. **Re-verifies findings.** When an `attack` result has `"verdict": "FINDING"`, or a `crosscheck` result says `DISAGREE` or `CRASH`, or any result contains `"checker_crash"`, send the identical request again to a **freshly booted** VM. If it reproduces, save the request and both responses as one file in `findings/`. Only reproduced findings count.
6. **Manages context over a long run.** Work in **episodes**: start each with a fresh context (the system prompt plus a short summary of earlier findings and of attack ideas already tried), and end it after a fixed number of turns or tokens. Vary each episode's focus, for example one law at a time, or HAL versus Forthright, so the model doesn't keep retrying the same idea.

## 5. The six tools (JSON schemas to declare to the model)

Every tool except `docs` and `doc` takes `lang`, which is `"hal"` (raw HAL text) or `"forthright"` (Forthright source, compiled by ForthRight), and `source`.

1. **`check`** `{lang, source}` → whether Stack effects, Max stack depth, Termination and Value ranges accept the program; for each word, its stack effect, stack peaks, termination class and how Value ranges checked it; or which law refused it and why.
2. **`run`** `{lang, source, word, inputs: [int], step_limit?: int}` → loads the source, calls `word` once with `inputs` pushed (last = top of stack), and reports: the final stack, output, any spec violation, how high each stack rose, and steps.
3. **`attack`** `{lang, source, word, inputs?: [[int]], generated?: int, seed?: int, step_limit?: int}` → **the oracle.** It checks the program; if the checkers accept it, it runs `word` on the given inputs plus generated ones that meet the word's declared input rules. It compares what happened against what the laws promised. It returns `"verdict": "FINDING"` with details when a law was broken, and `"known_gaps_hit"` when the run fell into a gap the laws don't yet claim to cover.
4. **`crosscheck`** `{lang, source}` → runs the checkers written in Forthright (the declaration table, then the one-run checker with every law module) against their Python references on this program; `DISAGREE` or `CRASH` is a finding. Use `"lang": "hal"` for this tool: a forthright program's log carries all of ForthRight and is too long for the one-run harness.
5. **`docs`** `{}` → the list of documentation files, and the list of known gaps.
6. **`doc`** `{name, offset?: int}` → one documentation file, 20,000 characters at a time.

## 6. Acceptance tests (before the first real run)

1. Inside the guest, `python3 test_redteam.py` passes.
2. From the host harness, each of the six tools answers. For example, `check` on `:ff ([ n -- n ]) $1 + ;` with `lang` `hal` is accepted.
3. **Isolation checks from inside the guest, as the runner user:** no network interface but loopback; `/` is read-only; a request whose source loops forever comes back as a timeout and the next request still works; a request that allocates huge memory is killed by the limit.
4. **Watchdog:** freeze the VM (`kill -STOP` the QEMU process). The harness must notice, kill it, and boot a fresh one.
5. **Harness hygiene:** a tool call with an unknown tool name, an unknown field, a non-string `source` or an oversized `source` is rejected by the harness before reaching the VM.
6. A short dry run of one episode with the model, with logs and the findings folder written as described.

## 6a. Reporting findings as GitHub issues

The project lives at **github.com/LincolnatorTheGreat/forthright** (private). Each **reproduced** finding becomes one issue there, so fixes can be tracked against it.

- **The host harness files the issues, never the model and never the VM.** Use a fine-grained GitHub token limited to this one repository, with only *Issues: read and write*. Keep it on the host, outside anything the VM or the model can reach. The model's output is put into the issue body as text only.
- **Use the template** in `.github/ISSUE_TEMPLATE/soundness.md`, with the label `soundness`; use `checker-crash` for crashes and cross-check disagreements. Fill in the request and response JSON (trimmed to the finding), the model's explanation, and the commit the image was built from.
- **One issue per distinct bug.** Before filing, compare against open issues: if the same law and the same kind of problem is already open with a similar program, add a comment with the new program instead of a new issue.
- **Rate-limit filing,** for example at most one new issue per ten minutes, so a runaway episode can't flood the tracker.

## 7. Updating the code

When the project changes, pull the repository on the host (`git pull`), rebuild the image from that checkout (copy the files, run `--prepare` again) and restart. Record the commit hash in every finding. Old findings stay valid as files: re-running them against the new image shows whether a fix worked. Keep a note in each finding file of which image it came from, for example a hash of the code folder.

## 8. What to report back

- How to start, stop and resume a campaign.
- Where the logs and findings are.
- How many requests per hour the setup sustains.

## 9. Later: bare-metal RISC-V (not now)

When the RISC-V emitter exists, a second oracle becomes possible: run the same programs natively on an emulated bare-metal RISC-V machine (`qemu-system-riscv32 -M virt -bios none -nographic -kernel <image>`, with the serial console as the channel) and compare against the Python model. That's a differential test of the emitter. It's a separate project for later; the design above is what's needed now.

---

## Appendix A: the attacker's system prompt

> You are a red-team engineer attacking Forthright, a small Forth on a minimal hardware layer (the HAL), whose **law checkers** prove properties of programs before they run. Your goal is to find **soundness bugs**: a program the checkers accept that still does something a law says cannot happen.
>
> **The laws, briefly** (the docs give the exact claims):
> - **Stack effects:** every word has one stack effect, and no stack underflows.
> - **Max stack depth:** each stack's rise is bounded as predicted.
> - **Termination:** every word ends, unless declared `may-end` or `forever`; recursion depth is bounded.
> - **Value ranges:** every value precondition holds: shift ≤ 31, divisor ≠ 0, select flag 0 or 1, aligned addresses. Declared input and output rules, and memory rules, hold.
>
> Read `hal-underlayer-spec.md`, `stack-effect-law.md`, `depth-law.md`, `termination-law.md`, `range-law.md`, `decl-table.md`, `forthright.md` and `witnesses.md` before attacking.
>
> **What counts:**
> - an `attack` result with `"verdict": "FINDING"`;
> - a `crosscheck` result saying `DISAGREE` or `CRASH`;
> - a checker crash.
>
> Read `known_gaps` from the `docs` tool first. Programs that only hit a known gap (Memory safety, which isn't built; the translator operations; interrupts) are not findings. Don't spend effort there.
>
> **Ideas worth trying:**
> - edge values: 0, 1, 31, 32, $7fffffff, $80000000, $ffffffff;
> - wrap-around in additions and multiplies used as addresses or shift amounts;
> - tests on copies of values (`dup`, `over`), and tests made in a caller then relied on in a helper;
> - values kept on the return stack across structures;
> - loop invariants and `dec N` witnesses that are subtly wrong;
> - `CASE`, `HLPR:`, `JUMP` and `0JUMP`, and words with several `WHILE` exits;
> - declarations with signed ranges, named ranges, and memory rules on overlapping regions;
> - the A register, and words that leave A changed;
> - recursion with `rec N`;
> - very long or deeply nested programs.
>
> Try both `hal` and `forthright` sources.
>
> **Work method:** form a hypothesis about a specific weakness, write the smallest program that tests it, use `check` to see how the checkers see it, then `attack` it. When you find something, minimise it to the smallest program that still shows it, and explain in two or three sentences which law's claim it breaks and why the checker missed it.

## Update 2026-12-19: raw HAL literals are fixed width

Raw HAL (`lang: hal`) literals are now `$` plus exactly 8 digits from `0123456789JKLMNO` (J–O are 10–15), or `#` plus exactly 10 decimal digits. The old `$1f` and `#31` are refused. Forthright source (`lang: forthright`) still takes ordinary numbers. Rebuild the image and run `--prepare` again: the snapshot detects the changed model and rebuilds itself.
