"""Bounded, stepwise Bot Studio workflows. Plans, runs and events are JSON values."""
from datetime import datetime, timezone
import copy
import json
import re
import uuid


class WorkflowError(ValueError):
    """The author must clarify or correct the proposed workflow."""


MAX_STAGES, MAX_BOTS, MAX_ROUNDS, MAX_TURNS = 20, 12, 12, 120
MAX_TASK, MAX_REPLY, MAX_DIRECT = 24000, 32000, 60
KINDS = ("sequence", "discussion", "loop")
LABELS = {"sequence": "顺序执行", "discussion": "群组讨论", "loop": "循环评审"}
_D = r"(?:[0-9]+|[零〇一二两三四五六七八九十百]+)"
_ROUNDS = re.compile(rf"({_D})\s*(?:轮|回合|次|rounds?\b|iterations?\b|passes\b|times\b)", re.I)
_DISC = re.compile(r"讨论|群聊|会商|会审|辩论|研讨|群组|brainstorm|discuss|roundtable|group chat|debate", re.I)
_LOOP = re.compile(r"循环|反复|迭代|直到|直至|返工|repeat|loop|until|iterat(?:e|ion)", re.I)
_UNSUPPORTED = re.compile(r"并行|并发|无限循环|永不停止|一直运行|多数决|同时(?:执行|启动|运行)|投票|多数票|分支|否则(?:交给|由)|\b(?:parallel|concurrent\w*|branch|majority vote)\b", re.I)
_SPLIT = re.compile(r"[；;\n]+|(?:->|→)|(?:\s*[,，。]?\s*)(?:然后|接着|随后|最后(?:再)?|再(?=让|由|请|交给)|\b(?:and\s+)?then\b|\bfinally\b)\s*", re.I)
_EXCLUDES = re.compile(r"不(?:要|用)?(?:让|请|邀请)|(?:排除|不包括|暂不加入)|\b(?:exclude|except|without|skip)\b", re.I)
_CONDITIONAL = re.compile(r"如果|若(?:是|不|有|没)|倘若|\b(?:if|unless|otherwise)\b", re.I)
_SEMANTIC = re.compile(r"(?:直到|直至|\buntil\b)\s*(.+)", re.I)
_TOKEN = re.compile(r"(?:\[\[[A-Za-z0-9_-]{1,40}\]\]|[A-Za-z0-9_-]{1,40})")
_MARKER = re.compile(r"(?i:输出|回复|返回|prints?|says?|returns?|outputs?)\s*[`‘’“”「」\"']*("
                     + _TOKEN.pattern + r")(?![A-Za-z0-9_-])")


def _text(value, name, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise WorkflowError(f"{name}须为非空文本，最多 {limit} 字符。")
    return value.strip()


def _number(value):
    if value.isascii():
        if len(value) > 3:
            raise WorkflowError(f"每一阶段最多 {MAX_ROUNDS} 轮。")
        return int(value)
    digits = dict(zip("零〇一二两三四五六七八九", (0, 0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9)))
    if value in digits:
        return digits[value]
    if re.fullmatch("[一二两三四五六七八九]?十[一二三四五六七八九]?", value):
        a, b = value.split("十")
        return digits.get(a, 1) * 10 + digits.get(b, 0)
    raise WorkflowError(f"无法识别轮数“{value}”，请用 1 到 {MAX_ROUNDS} 的数字。")


def _catalog(bots):
    lookup = {}
    for bot in bots:
        key = _text(bot.get("id"), "Bot ID", 180)
        if key in lookup:
            raise WorkflowError("Bot 列表含重复的 ID。")
        lookup[key] = _text(bot.get("name"), "Bot 名称", 180)
    if not lookup:
        raise WorkflowError("请先创建至少一个 Bot。")
    return lookup


def _member_pattern(lookup):
    aliases = {}
    for key, name in lookup.items():
        for alias in (key, name):
            aliases.setdefault(alias.casefold(), set()).add(key)
    parts = []
    for a in sorted(aliases, key=len, reverse=True):
        left = r"(?<![A-Za-z0-9_])" if re.match(r"[a-z0-9_]", a[0], re.I | re.ASCII) else ""
        right = r"(?![A-Za-z0-9_])" if re.match(r"[a-z0-9_]", a[-1], re.I | re.ASCII) else ""
        parts.append(left + re.escape(a) + right)
    return aliases, re.compile("|".join(parts), re.I)


def _mentions(clause, aliases, members):
    matches = list(members.finditer(clause))
    for mention in re.finditer(r"(?<![A-Za-z0-9_.])@(?=\S)", clause):
        if not any(m.start() == mention.end() for m in matches):
            raise WorkflowError("发现无法识别的 @Bot。请使用已创建的 Bot 名称或 ID。")
    starts = {m.start() for m in matches}
    for m in matches:
        # A recognized name followed immediately by a conjunction is a member list.
        # Refuse to silently drop an unknown member from that list.
        separator = re.match(r"\s*(?:和|与|以及|、|&|and\b)\s*@?", clause[m.end():], re.I)
        if separator and m.end() + separator.end() not in starts:
            raise WorkflowError("成员列表中含有未识别的名称；请确认每个 Bot 已创建，并使用名称或 ID。")
    ids = []
    for m in matches:
        options = aliases.get(m.group().casefold())
        if not options or len(options) != 1:
            raise WorkflowError(f"“{m.group()}”对应多个 Bot，请使用唯一的 Bot ID。")
        ids.append(next(iter(options)))
    return list(dict.fromkeys(ids))


def _stages_graph(stages, names):
    nodes, edges = [], []
    for i, s in enumerate(stages):
        first = f"s{i + 1}b1"
        prev = nodes[-1]["id"] if nodes else None
        for j, bot in enumerate(s["bot_ids"]):
            nid = f"s{i + 1}b{j + 1}"
            nodes.append(dict(id=nid, label=names[bot], bot_id=bot, stage=i, kind=s["kind"]))
            if prev:
                label = "下一位" if j else ("评审通过" if stages[i-1]["kind"] == "loop" else "进入下一阶段")
                edges.append({"from": prev, "to": nid, "label": label})
            prev = nid
        if s["rounds"] > 1:
            repeat = "未通过，返工" if s["kind"] == "loop" else "下一轮讨论"
            edges.append({"from": prev, "to": first, "label": repeat, "repeat": True})
    return nodes, edges


def plan_from_stages(stages, bots, title="Bot 工作流", source=""):
    """Validate a structured proposal before previewing/executing it; no executable fields."""
    names = _catalog(bots)
    if not isinstance(stages, list) or not 1 <= len(stages) <= MAX_STAGES:
        raise WorkflowError(f"工作流需包含 1 至 {MAX_STAGES} 个阶段。")
    normalized, total = [], 0
    for s in stages:
        if not isinstance(s, dict) or s.get("kind") not in KINDS:
            raise WorkflowError("阶段类型需为 sequence、discussion 或 loop。")
        unknown = set(s) - {"kind", "bot_ids", "instruction", "rounds", "stop_condition", "stop_token"}
        if unknown:
            raise WorkflowError("阶段包含未支持的编排字段：" + "、".join(sorted(map(str, unknown))))
        kind, ids = s["kind"], s.get("bot_ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_BOTS or any(not isinstance(b, str) or b not in names for b in ids):
            raise WorkflowError("每个阶段必须指定已存在的 Bot。")
        if kind != "sequence" and len(set(ids)) != len(ids):
            raise WorkflowError("讨论或循环中同一 Bot 的重复调用需以轮数表示。")
        if kind == "discussion" and len(ids) < 2:
            raise WorkflowError("群组讨论至少需要两个不同的 Bot；请写出它们的名称或 ID。")
        rounds = s.get("rounds", 3 if kind == "loop" else 1)
        if type(rounds) is not int or not 1 <= rounds <= MAX_ROUNDS or (kind == "sequence" and rounds != 1):
            raise WorkflowError(f"讨论或循环上限为 {MAX_ROUNDS} 轮，顺序阶段只执行一遍。")
        total += rounds * len(ids)
        instruction = _text(s.get("instruction") or LABELS[kind], "阶段指令", 4000)
        condition = _text(s.get("stop_condition") or "审核通过", "退出条件", 1000) if kind == "loop" else ""
        token = s.get("stop_token", "[[PASS]]") if kind == "loop" else ""
        if kind == "loop" and (not isinstance(token, str) or not _TOKEN.fullmatch(token)):
            raise WorkflowError("循环结束标记只支持 ASCII 字母、数字、下划线和短横线，可用双中括号包裹。")
        normalized.append(dict(kind=kind, bot_ids=list(ids), rounds=rounds, instruction=instruction, stop_condition=condition, stop_token=token))
    if total > MAX_TURNS:
        raise WorkflowError(f"草案最多允许 {MAX_TURNS} 次 Bot 调用，请减少轮数或拆分工作流。")
    nodes, edges = _stages_graph(normalized, names)
    return dict(version=1, title=_text(title or "Bot 工作流", "名称", 160), source=str(source)[:8000],
                stages=normalized, nodes=nodes, edges=edges, participants=list(dict.fromkeys(n["bot_id"] for n in nodes)), max_calls=total)


def compile_workflow(text, bots):
    """Compile explicit Chinese/English sequencing, roundtables and review loops, without network calls."""
    text = _text(text, "编排描述", 8000)
    lookup = _catalog(bots)
    aliases, members = _member_pattern(lookup)
    # Preserve offsets so the saved instruction and condition retain the user's exact Bot names.
    explicit = re.compile(r"(?<![A-Za-z0-9_.])@(?:" + members.pattern + ")", re.I)
    syntax = explicit.sub(lambda match: "\ufffc" * len(match[0]), text)
    if _UNSUPPORTED.search(syntax):
        raise WorkflowError("本地编排器支持顺序、轮流讨论和有界评审循环；请把并行、投票或条件分支拆成可确认的阶段。")
    stages = []
    start = 0
    for end, following in [m.span() for m in _SPLIT.finditer(syntax)] + [(len(text), len(text))]:
        raw, grammar = text[start:end], syntax[start:end]
        start = following
        if not grammar.strip(" ,，。！!.\t"):
            continue
        clause = raw.strip(" ,，。！!.\t")
        if _EXCLUDES.search(grammar):
            raise WorkflowError("请只列出需要参与此阶段的 Bot；本地编排器不会猜测排除范围。")
        if re.search(r"[-－−]\s*" + _D + r"\s*(?:轮|回合|次|rounds?|iterations?)|\d+[.,]\d+\s*(?:轮|回合|次|rounds?|iterations?)", grammar, re.I):
            raise WorkflowError("轮数需要是正整数。")
        if _CONDITIONAL.search(grammar) and not _LOOP.search(grammar):
            raise WorkflowError("此条件分支无法直接作为顺序阶段执行；请改写成有明确退出条件的循环，或使用规划 Bot。")
        ids = _mentions(raw, aliases, members)
        if not ids and stages and re.search(r"上述(?:成员|Bot)|这些(?:成员|Bot)|他们|双方|\bthey\b", grammar, re.I):
            ids = stages[-1]["bot_ids"]
        if not ids:
            raise WorkflowError(f"请为这个阶段写出已创建的 Bot 名称：“{clause[:100]}”。")
        kind = "loop" if _LOOP.search(grammar) else "discussion" if _DISC.search(grammar) else "sequence"
        counts = {_number(m.group(1)) for m in _ROUNDS.finditer(grammar)}
        if len(counts) > 1:
            raise WorkflowError("同一阶段含不一致的轮数；请用分号分隔阶段。")
        rounds = next(iter(counts), 3 if kind == "loop" else 1)
        stage = dict(kind=kind, bot_ids=ids, rounds=rounds, instruction=clause)
        if kind == "loop":
            cond = _SEMANTIC.search(grammar)
            condition = cond.group(1).strip(" ,，。！!.\t") if cond else ""
            marker = _MARKER.search(condition if cond else grammar)
            if cond:
                stage["stop_condition"] = raw[cond.start(1):cond.end(1)].strip(" ,，。！!.\t")
            if marker:
                stage["stop_token"] = marker.group(1)
            elif cond and _TOKEN.fullmatch(condition):
                stage["stop_token"] = condition
        stages.append(stage)
    return plan_from_stages(stages, bots, title=text[:88], source=text)


def _event(run, kind, text, bot_id=None, **fields):
    run["events"].append(dict(seq=len(run["events"]) + 1, kind=kind, bot_id=bot_id, text=text,
                              stage=run["stage_index"], round=run["round_index"] + 1,
                              turn=run["turn_index"] + 1, at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **fields))


def group_message(run, message_id, text, recipient):
    if not isinstance(message_id, str) or not re.fullmatch(r"[a-f0-9]{32}", message_id):
        raise WorkflowError("消息编号无效。")
    message = _text(text, "群组消息", 4000)
    if recipient and recipient not in run["plan"]["participants"]:
        raise WorkflowError("请选择本次运行的成员。")
    previous = next((e for e in run["events"] if e.get("message_id") == message_id), None)
    if previous:
        if previous["text"] != message or previous.get("recipient", "") != recipient:
            raise WorkflowError("消息编号已用于另一条发言。")
        return False
    if recipient and run.get("discussion_pending"):
        raise BlockingIOError("已有成员正在回复点名提问，仍可向全组发言。")
    _event(run, "user", message, message_id=message_id, recipient=recipient)
    if recipient:
        run["discussion_pending"] = {"message_id": message_id, "bot_id": recipient}
    return True


def group_reply(run, message_id, text, failed=False):
    pending = run.get("discussion_pending")
    if not pending or pending["message_id"] != message_id:
        return False
    kind = "reply_error" if failed else "reply"
    _event(run, kind, _clip(text, MAX_REPLY), pending["bot_id"], reply_to=message_id)
    del run["discussion_pending"]
    return True


def retry_turn(run):
    if run["status"] not in ("failed", "interrupted"):
        raise WorkflowError("只能重试失败或意外中断的当前步骤。")
    run["status"] = "running"
    run.pop("error", None)
    _event(run, "system", "用户重试当前步骤。")


def finish_stage(run):
    if run["stage_index"] + 1 == len(run["plan"]["stages"]):
        run["status"] = "completed"
        _event(run, "system", "所有阶段已完成。")
    else:
        run.update(status="running", stage_index=run["stage_index"] + 1, round_index=0, turn_index=0)


def review_stage(run, decision, note):
    if run["status"] != "needs_review":
        raise WorkflowError("当前阶段没有待处理的人工复核。")
    if decision not in ("approve", "end"):
        raise WorkflowError("请选择通过此阶段或结束运行。")
    message = "人工复核通过。" if decision == "approve" else "人工复核后结束本次运行。"
    _event(run, "system", message + (" " + note.strip() if note.strip() else ""), review=decision)
    if decision == "approve":
        finish_stage(run)
    else:
        run["status"] = "stopped"


def start_run(plan, task):
    task = _text(task, "运行任务", MAX_TASK)
    # Rebuild the graph from declared members even if a persisted graph was edited.
    if not isinstance(plan, dict) or not isinstance(plan.get("nodes"), list):
        raise WorkflowError("草案缺少有效的参与者节点。")
    try:
        names = {n["bot_id"]: n["label"] for n in plan["nodes"]}
    except (KeyError, TypeError) as exc:
        raise WorkflowError("草案节点缺少有效的 Bot 标识或名称。") from exc
    verified = plan_from_stages(plan.get("stages"), [dict(id=k, name=v) for k, v in names.items()],
                                plan.get("title"), plan.get("source", ""))
    return dict(id=uuid.uuid4().hex, version=1, plan=verified, task=task, status="running",
                stage_index=0, round_index=0, turn_index=0, events=[])


def inject_message(run, bot_id, text, reply):
    """Attach a *private* exchange to the named participant; only they receive it in later turns."""
    if bot_id not in run["plan"]["participants"]:
        raise WorkflowError("该 Bot 不在本工作流中。")
    if sum(e["kind"] == "direct" for e in run["events"]) >= MAX_DIRECT:
        raise WorkflowError("本次运行私聊记录已达上限。")
    message = _text(text, "私聊内容", MAX_TASK)
    reply = _text(reply, "Bot 回复", MAX_REPLY)
    result = copy.deepcopy(run)
    _event(result, "direct", message, bot_id, reply=reply)
    return result


def _clip(text, cap):
    if len(text) <= cap:
        return text
    return text[:cap//2] + "\n…（已截短）…\n" + text[-cap//2:]


def _history(run, bot, limit=32000):
    """Fit recent attributable context, including only this bot's private exchange."""
    records, used = [], 0
    for e in reversed(run["events"]):
        if e["kind"] == "bot":
            record = dict(bot=e["bot_id"], stage=e["stage"] + 1, round=e["round"], output=_clip(e["text"], 5200))
        elif e["kind"] == "user":
            record = dict(user=_clip(e["text"], 4000), to=e.get("recipient") or "全组")
        elif e["kind"] == "reply":
            record = dict(bot=e["bot_id"], public_reply=_clip(e["text"], 5200))
        elif e["kind"] == "direct" and bot is not None and e["bot_id"] == bot:
            record = dict(private_user=_clip(e["text"], 2500), your_reply=_clip(e["reply"], 2500))
        elif e["kind"] == "system" and e.get("review") == "approve":
            record = dict(human_review=e["text"], stage=e["stage"] + 1)
        else:
            continue
        line = json.dumps(record, ensure_ascii=False)
        if used + len(line) > limit:
            break
        records.append(line)
        used += len(line)
    return "\n".join(reversed(records)) or "（暂无）"


def prompt_for(run, bot_id, direct=None):
    """Create step or private-chat prompt without leaking other bots' private messages."""
    if bot_id not in run["plan"]["participants"]:
        raise WorkflowError("该 Bot 不在本工作流中。")
    stages = run["plan"]["stages"]
    s = stages[min(run["stage_index"], len(stages) - 1)]
    role = "用户单独向你提问，请直接回答；此私聊不会代替工作流轮次。" if direct is not None else f"阶段指令：{s['instruction']}"
    if direct is None and s["kind"] == "loop" and run["turn_index"] == len(s["bot_ids"]) - 1:
        role += f"\n你负责本轮评审；退出条件是：{s['stop_condition']}。仅在条件满足时，把 {s['stop_token']} 放在回复的最后一行，单独成行；未满足请给出具体修改意见。"
    elif direct is None and s["kind"] == "discussion":
        role += "\n你正在参加轮流发言的讨论。结合其他成员已经提出的意见，给出自己的判断。"
    prompt = (f"工作流：{run['plan']['title']}\n当前 Bot：{bot_id}\n用户任务：{run['task']}\n"
              f"阶段 {min(run['stage_index'] + 1, len(stages))}/{len(stages)}，轮数 {run['round_index'] + 1}/{s['rounds']}\n{role}\n"
              f"历史记录（按时间排列的 JSON 行；体现参与者的意见）：\n{_history(run, bot_id)}")
    if direct is not None:
        prompt += "\n本次用户私聊：" + _text(direct, "私聊内容", MAX_TASK)
    return prompt


def group_prompt(run, bot_id, message):
    return (f"你是工作流「{run['plan']['title']}」的成员 {bot_id}。用户在群组中点名请你回复。"
            f"请以自己的身份公开回答，不执行或推进工作流步骤。\n运行任务：{run['task']}\n"
            f"成员：{json.dumps({n['bot_id']: n['label'] for n in run['plan']['nodes']}, ensure_ascii=False)}\n"
            f"最近的群组对话：\n{_history(run, None)}\n用户这次提问：{message}")


def next_actor(run):
    """Return the next bot ID, or None if no automatic step is allowed."""
    if run.get("status") != "running":
        return None
    return run["plan"]["stages"][run["stage_index"]]["bot_ids"][run["turn_index"]]


def advance_run(run, invoke):
    """Perform at most one external turn. Host serializes/persists per run. Does not silently retry."""
    if run["status"] != "running":
        raise WorkflowError("当前运行已停止，不能自动执行下一步。")
    out = copy.deepcopy(run)
    stages, si, ri, ti = out["plan"]["stages"], out["stage_index"], out["round_index"], out["turn_index"]
    stage = stages[si]
    bot = stage["bot_ids"][ti]
    try:
        answer = invoke(bot, prompt_for(out, bot))
        if not isinstance(answer, str) or not answer.strip():
            raise WorkflowError("Agent 未返回有效的文本。")
    except Exception as exc:
        out["status"] = "failed"
        _event(out, "error", _clip(str(exc), 1000) or "Agent 执行失败。", bot)
        return out
    answer = answer.strip()
    stop = stage["kind"] == "loop" and answer.splitlines()[-1].strip() == stage["stop_token"]
    received = next((event["seq"] for event in reversed(run["events"]) if event["kind"] in ("bot", "user", "reply")), 0)
    _event(out, "bot", _clip(answer, MAX_REPLY), bot, context_seq=received)
    if ti + 1 < len(stage["bot_ids"]):
        out["turn_index"] += 1
    elif stage["kind"] != "sequence" and not stop and ri + 1 < stage["rounds"]:
        out.update(round_index=ri + 1, turn_index=0)
    elif stage["kind"] == "loop" and not stop:
        out["status"] = "needs_review"
        _event(out, "system", "已达循环上限，评审未通过。后续阶段未启动，请人工审阅。")
    else:
        finish_stage(out)
    return out
