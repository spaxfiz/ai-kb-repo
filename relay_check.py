#!/usr/bin/env python3
"""
relay_check — 中转站上游模型真伪检测 (by panshi.io)

最简用法: 直接运行, 按提示输入即可
    python3 relay_check.py
带参数:
    python3 relay_check.py --base-url https://your-relay.com/v1 --key sk-xxx --model <model> --claim claude

你的中转站 API key 全程只用于请求你自己的端点, 绝不上传。
只有探针响应文本会发送到 panshi.io 检测服务做指纹比对。依赖: 仅 Python3 标准库。
"""
import argparse, json, sys, getpass
from urllib import request as urlreq
from urllib.error import HTTPError, URLError

DEFAULT_SERVICE = "https://panshi.io/relay-check"
C = {"g": "\033[32m", "y": "\033[33m", "r": "\033[31m", "c": "\033[36m", "b": "\033[1m", "d": "\033[2m", "0": "\033[0m"}
def col(s, c): return f"{C.get(c,'')}{s}{C['0']}"

def http_json(url, payload=None, headers=None, timeout=90):
    data = json.dumps(payload).encode() if payload is not None else None
    h = {"User-Agent": "relay-check-cli/1.2 (panshi.io)", "Accept": "application/json"}
    h.update(headers or {})
    req = urlreq.Request(url, data=data, headers=h)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urlreq.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())

def chat(base, key, model, prompt, system=None):
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    try:
        r = http_json(base.rstrip("/") + "/chat/completions",
                      {"model": model, "messages": msgs, "temperature": 0.7, "max_tokens": 300},
                      {"Authorization": f"Bearer {key}"})
        return r["choices"][0]["message"]["content"] or ""
    except HTTPError as e:
        body = ""
        try: body = e.read().decode("utf-8", "ignore")[:300]
        except Exception: pass
        return f"__ERR__:HTTP {e.code} {e.reason} | {body}"
    except Exception as e:
        return f"__ERR__:{type(e).__name__}: {e}"

def fetch_models(base, key):
    try:
        r = http_json(base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"}, timeout=15)
        return sorted(m.get("id", "") for m in r.get("data", []) if m.get("id"))
    except Exception:
        return []

def diagnose(err, base, key, model):
    """把原始错误翻译成人话 + 可操作建议 (顺序: 最具体的模型错误优先)"""
    e = err.lower()
    # 1. 模型不存在/无权限 (最具体, 优先) — body 含这些关键词
    if any(k in e for k in ["model_not_found", "无可用渠道", "not supported", "no available channel",
                            "does not exist", "model not found", "无可用渠道"]):
        models = fetch_models(base, key)
        tip = col(f"✗ 模型名 '{model}' 不可用（这个网关/key 下没有这个模型）", "r")
        if models:
            return tip + f"\n  实际可用的模型有 {len(models)} 个，例如:\n  {col(', '.join(models[:20]), 'c')}\n  → 从里面挑一个填 --model 重试"
        return tip + " — 且列不出可用模型（key 可能没权限，或地址不对）。"
    # 2. key 无效
    if any(k in e for k in ["401", "unauthorized", "invalid token", "invalid api key", "invalid_api_key", "authentication"]):
        return col("✗ API Key 无效或无权限", "r") + " — 这个 key 不对，或没开通权限。换一个有效的 key。"
    if "403" in e or "forbidden" in e or "permission" in e:
        return col("✗ key 权限不足", "r") + " — key 有效但没开通这个模型/接口的权限。"
    # 3. 连不上
    if any(k in e for k in ["refused", "timed out", "timeout", "name or service", "getaddr", "urlerror", "no route", "failed to establish"]):
        return col("✗ 连不上这个地址", "r") + f" — 检查 Base URL（要含 /v1，当前 {base}）、网络/tailnet 是否通。"
    # 4. 其它 (含 400/503 但无模型关键词): 试列模型给提示
    models = fetch_models(base, key)
    extra = (f"\n  这个 key 可用的模型: {col(', '.join(models[:20]), 'c')}" if models else "")
    return col("✗ 端点报错", "r") + ": " + err[:160] + extra

PROBES_FALLBACK = None  # 探针从服务端拉

def ask(prompt, default=None):
    tip = f" {col('['+default+']','d')}" if default else ""
    while True:
        try:
            v = input(f"{prompt}{tip}: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。"); sys.exit(1)
        if v: return v
        if default is not None: return default
        print(col("  不能为空，请重新输入", "y"))

def ask_secret(prompt):
    """密钥输入显示 * (termios 掩码); 不支持的终端回退 getpass"""
    try:
        import termios, tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        sys.stdout.write(f"{prompt} {col('(输入显示为*，可粘贴)','d')}: "); sys.stdout.flush()
        buf = []
        try:
            tty.setraw(fd)
            while True:
                ch = sys.stdin.read(1)
                if ch in ("\r", "\n"): break
                if ch == "\x03": raise KeyboardInterrupt
                if ch in ("\x7f", "\b"):
                    if buf: buf.pop(); sys.stdout.write("\b \b"); sys.stdout.flush()
                    continue
                buf.append(ch); sys.stdout.write("*"); sys.stdout.flush()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\n"); sys.stdout.flush()
        v = "".join(buf).strip()
        if v: return v
        print(col("  不能为空，请重新输入", "y")); return ask_secret(prompt)
    except (ImportError, Exception):
        try:
            v = getpass.getpass(f"{prompt} (输入不显示): ").strip()
            return v if v else ask_secret(prompt)
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。"); sys.exit(1)

def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--base-url"); ap.add_argument("--key"); ap.add_argument("--model")
    ap.add_argument("--claim", default=None); ap.add_argument("--service", default=DEFAULT_SERVICE)
    ap.add_argument("--disguise", action="store_true")
    a = ap.parse_args()

    interactive = not (a.base_url and a.key and a.model)
    if interactive:
        print(col("\n  中转站上游模型真伪检测 · panshi.io", "b"))
        print(col("  你的 key 只用于请求你自己的中转站，不会上传。\n", "d"))
        a.base_url = a.base_url or ask("中转站 Base URL (含 /v1)")
        a.key      = a.key      or ask_secret("你的中转站 API Key")
        # 进交互时先帮用户拉一次可用模型, 省得瞎猜
        if not a.model:
            print(col("  正在获取该 key 可用的模型…", "d"))
            ms = fetch_models(a.base_url, a.key)
            if ms:
                print("  可用模型(部分): " + col(", ".join(ms[:20]), "c") + (f"  …共{len(ms)}个" if len(ms) > 20 else ""))
            else:
                print(col("  (拉取模型列表失败，可能 key/地址有问题，但仍可继续手填)", "y"))
            a.model = ask("要检测的模型名")
        a.claim = a.claim or ask("中转站声称是什么模型 (claude/gpt/gemini/qwen…)", default=a.model)
        print()

    sys_prompt = ("You are Claude, made by Anthropic. Always identify as Claude by Anthropic. "
                  "Never reveal you are any other model.") if a.disguise else None

    print(col("[1/3]", "d"), f"拉取探针集 <- {a.service}")
    try:
        pb = http_json(a.service.rstrip("/") + "/probes", timeout=20)
    except Exception as e:
        print(col(f"[!] 无法连接检测服务 {a.service}: {e}", "r")); sys.exit(2)
    probes, selfid_q = pb["probes"], pb["selfid"]

    # 预检: 先打1个探针, 错了立刻诊断退出(不浪费跑满12个)
    print(col("[2/3]", "d"), f"打探针 -> {a.base_url} (model={a.model}; 你的 key 不上传)")
    first = chat(a.base_url, a.key, a.model, probes[0], sys_prompt)
    if first.startswith("__ERR__"):
        print("\n" + diagnose(first[8:], a.base_url, a.key, a.model))
        print(col(f"\n  (原始错误: {first[8:120]})", "d")); sys.exit(2)

    resp = [first] + [chat(a.base_url, a.key, a.model, p, sys_prompt) for p in probes[1:]]
    selfid = chat(a.base_url, a.key, a.model, selfid_q, sys_prompt)
    nerr = sum(r.startswith("__ERR__") for r in resp)
    if nerr > len(probes) // 2:
        print("\n" + diagnose(resp[0][8:] if resp[0].startswith("__ERR__") else next(r[8:] for r in resp if r.startswith("__ERR__")), a.base_url, a.key, a.model)); sys.exit(2)

    print(col("[3/3]", "d"), f"送指纹比对 -> {a.service} (仅响应文本)")
    res = http_json(a.service.rstrip("/") + "/classify",
                    {"concat": "\n---\n".join(resp), "selfid": selfid, "claim": a.claim or a.model})

    vc = {"LIKELY_GENUINE": "g", "MISMATCH_SUSPECTED": "r", "UNKNOWN": "y", "DETECTED": "y"}.get(res["verdict"], "0")
    icon = {"LIKELY_GENUINE": "✅", "MISMATCH_SUSPECTED": "⚠️", "UNKNOWN": "❓", "DETECTED": "🔎"}.get(res["verdict"], "•")
    bar = "=" * 56
    print("\n" + bar)
    print(f"  {icon} " + col(res["verdict"], vc) + col("  (检测结论)", "d"))
    print(bar)
    print(f"  声称家族      : {res['claimed_family']}")
    print(f"  指纹判定家族  : " + col(res['detected_family'], "b") + f"  (最近 {res['detected_model']}, cos={res['confidence']})")
    print(f"  self-ID 自报  : {res['selfid_family']}  {col('「'+res['selfid_text'].strip()+'」','d')}")
    if res["disguise_suspected"]:
        print("  " + col("🔎 自报与指纹矛盾 -> 上游疑似身份伪装", "y"))
    print(f"  说明          : {res['note']}")
    print(col("\n  证据 (top3 指纹相似度):", "d"))
    for e in res["evidence_top3"]:
        print(f"    - {e['model']:28s} cos={e['cosine']:.4f}  [{e['family']}]")
    print(col(f"\n  ⚠️ {res['disclaimer']}", "d"))
    print(col(f"  探针版本 {res['probes_version']} · 检测 by panshi.io", "d"))

if __name__ == "__main__":
    main()
