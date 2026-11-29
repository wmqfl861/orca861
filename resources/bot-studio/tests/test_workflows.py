import json
import unittest

from studio.workflows import (
    WorkflowError, advance_run, compile_workflow, inject_message,
    next_actor, plan_from_stages, prompt_for, start_run,
)

BOTS = [
    {"id": "id-w", "name": "开发者"}, {"id": "id-q", "name": "审核员"},
    {"id": "id-p", "name": "设计师"}, {"id": "a", "name": "Alice"},
    {"id": "b", "name": "Bob"},
]


class WorkflowTests(unittest.TestCase):
    def test_compile_chinese_into_executable_graph(self):
        plan = compile_workflow(
            "先让 设计师 和 审核员 群组讨论 两轮；然后由 开发者 实现方案；"
            "最后让 开发者 和 审核员 循环修改，最多 3 轮，直到审核通过", BOTS)
        self.assertEqual([(s["kind"], s["bot_ids"], s["rounds"]) for s in plan["stages"]], [
            ("discussion", ["id-p", "id-q"], 2),
            ("sequence", ["id-w"], 1),
            ("loop", ["id-w", "id-q"], 3)])
        self.assertEqual(plan["max_calls"], 11)
        self.assertEqual(plan["participants"], ["id-p", "id-q", "id-w"])
        nodes = {n["id"] for n in plan["nodes"]}
        self.assertTrue(all(e["from"] in nodes and e["to"] in nodes for e in plan["edges"]))
        self.assertEqual([e["from"] for e in plan["edges"] if e.get("repeat")], ["s1b2", "s3b2"])

    def test_explicit_bot_names_are_not_workflow_operators(self):
        bots = [{"id": "analyst", "name": "并行讨论组"}, {"id": "writer", "name": "然后整理"}]
        plan = compile_workflow("请 @并行讨论组 分析，然后由 @然后整理 汇总", bots)
        self.assertEqual([(s["kind"], s["bot_ids"], s["instruction"]) for s in plan["stages"]],
                         [("sequence", ["analyst"], "请 @并行讨论组 分析"),
                          ("sequence", ["writer"], "由 @然后整理 汇总")])
        with self.assertRaises(WorkflowError):
            compile_workflow("让 @并行讨论组 和 @然后整理 并行执行", bots)

    def test_named_bracketed_stop_marker_is_used_for_actual_completion(self):
        plan = compile_workflow("让 审核员 迭代两轮，直到输出 `[[APPROVED]]`", BOTS)
        run = start_run(plan, "审核方案")
        self.assertEqual(advance_run(run, lambda *_: "[[PASS]]")["status"], "running")
        self.assertEqual(advance_run(run, lambda *_: "[[APPROVED]]")["status"], "completed")

    def test_reviewed_work_then_private_interrupt_and_exact_completion(self):
        plan = compile_workflow("开发者 和 审核员 循环修改，最多2轮，直到审核员输出 PASS；设计师 总结", BOTS)
        self.assertEqual(plan["stages"][0]["stop_token"], "PASS")
        original = start_run(plan, "制定项目方案")
        prompts = []
        outputs = iter(["初稿\nPASS", "检查失败，后续可输出 PASS", "改稿", "没有遗留问题\nPASS", "摘要"])
        def call(actor, prompt):
            prompts.append((actor, prompt))
            return next(outputs)
        run = advance_run(original, call)
        self.assertEqual(original["events"], [])
        self.assertIn("初稿", prompt_for(run, "id-q", direct="你收到什么？"))
        run = inject_message(run, "id-w", "私聊密语", "已收到")
        self.assertNotIn("私聊密语", prompt_for(run, "id-q", direct="在做什么？"))
        for _ in range(4):
            # A serialization boundary between every two turns represents a restart.
            run = advance_run(json.loads(json.dumps(run)), call)
        self.assertEqual([p[0] for p in prompts], ["id-w", "id-q", "id-w", "id-q", "id-p"])
        self.assertIn("私聊密语", prompts[2][1])
        self.assertNotIn("私聊密语", prompts[3][1])
        self.assertIn("摘要", run["events"][-2]["text"])
        self.assertEqual(run["status"], "completed")
        self.assertIsNone(next_actor(run))

    def test_insufficient_review_stops_and_does_not_execute_downstream(self):
        plan = compile_workflow("Alice and Bob repeat up to 2 rounds until DONE; 开发者 汇总", BOTS)
        run = start_run(plan, "Review a draft")
        calls = []
        def revise(bot, prompt):
            calls.append(bot)
            return "DONE" if bot == "a" else "not DONE"
        for _ in range(4):
            run = advance_run(run, revise)
        self.assertEqual((calls, run["status"]), (["a", "b", "a", "b"], "needs_review"))
        with self.assertRaises(WorkflowError):
            advance_run(run, revise)
        self.assertEqual(len(calls), 4)

    def test_discussion_transmits_all_recent_turns_and_finishes(self):
        plan = compile_workflow("Bob and Alice discuss 2 rounds, then 设计师 summarizes", BOTS)
        run = start_run(plan, "choose a design")
        seen = []
        def speak(bot, prompt):
            seen.append((bot, prompt))
            return f"member {bot} contribution {len(seen)}"
        for _ in range(5):
            run = advance_run(run, speak)
        self.assertEqual([x[0] for x in seen], ["b", "a", "b", "a", "id-p"])
        self.assertIn("member b contribution 1", seen[1][1])
        self.assertIn("member a contribution 2", seen[2][1])
        self.assertIn("member a contribution 4", seen[4][1])
        self.assertEqual(run["status"], "completed")

    def test_clarification_and_bounds(self):
        for text in ("陌生人写一个总结", "开发者 和 @Missing 讨论", "设计师 和 Bob 和 不存在的机器人 讨论",
                     "开发者 独自讨论10轮", "设计师、审核员讨论 0 轮", "设计师 和 审核员循环99轮",
                     "Alice writes only if Bob agrees", "不要让 开发者 改动项目", "设计师 和 审核员 讨论-1轮",
                     "开发者 和 审核员 并行", "开发者 和 审核员 讨论2轮又说3轮"):
            with self.subTest(text=text), self.assertRaises(WorkflowError):
                compile_workflow(text, BOTS)
        with self.assertRaises(WorkflowError):
            compile_workflow("审核员 写总结", [*BOTS, {"id":"other", "name":"审核员"}])
        with self.assertRaises(WorkflowError):
            plan_from_stages([{"kind":"loop", "bot_ids":["unknown"]}], BOTS)
        with self.assertRaises(WorkflowError):
            plan_from_stages([{"kind":"loop", "bot_ids":["a","b"], "rounds":10}] * 7, BOTS)

    def test_failing_driver_does_not_impersonate_real_output_or_retry(self):
        run = start_run(compile_workflow("Alice writes", BOTS), "fix text")
        def missing(_bot, _prompt):
            raise RuntimeError("CLI not installed")
        result = advance_run(run, missing)
        self.assertEqual((result["status"], result["events"][-1]["kind"]), ("failed","error"))
        self.assertIn("CLI not installed", result["events"][-1]["text"])
        self.assertFalse(any(e["kind"] == "bot" for e in result["events"]))
        with self.assertRaises(WorkflowError):
            advance_run(result, missing)

    def test_repeated_speaker_across_handoffs(self):
        plan = compile_workflow("开发者→审核员→开发者", BOTS)
        self.assertEqual([n["bot_id"] for n in plan["nodes"]], ["id-w","id-q","id-w"])

    def test_invalid_structured_proposal_is_not_a_workflow(self):
        cases = [{"kind":"sequence", "bot_ids":["a"], "if":"condition"}, {"kind":"parallel", "bot_ids":["a"]}, {"kind":"sequence", "bot_ids":["a"], "rounds":True},
                 {"kind":"loop", "bot_ids":["a","a"]}, {"kind":"loop", "bot_ids":["a"], "stop_token":"PASS.*"}]
        for stage in cases:
            with self.subTest(stage=stage), self.assertRaises(WorkflowError):
                plan_from_stages([stage], BOTS)
