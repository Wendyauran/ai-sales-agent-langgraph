import json
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.graph import app as agent_app
from agent.state import AgentState
from langchain_core.messages import HumanMessage, ToolMessage

SCENARIOS_PATH = Path(__file__).resolve().parent / "scenarios.json"


def load_scenarios() -> list[dict]:
    with open(SCENARIOS_PATH, encoding="utf-8") as f:
        return json.load(f)


def extract_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block["text"])
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts)
    return str(content)


def get_called_tool_names(messages) -> set[str]:
    names = set()
    for message in messages:
        if isinstance(message, ToolMessage):
            names.add(message.name)
    return names


def get_tool_call_args(messages, tool_name: str) -> dict:
    combined_args = {}
    for message in messages:
        tool_calls = getattr(message, "tool_calls", None)
        if not tool_calls:
            continue
        for tool_call in tool_calls:
            if tool_call["name"] == tool_name:
                combined_args.update({k: v for k, v in tool_call["args"].items() if v})
    return combined_args


def run_scenario(scenario: dict) -> dict:
    conversation_id = str(uuid4())
    state = AgentState(conversation_id=conversation_id, messages=[])

    for turn_text in scenario["messages"]:
        state.messages.append(HumanMessage(content=turn_text))
        result = agent_app.invoke(state)
        state = AgentState(**result)

    checks = {}

    checks["intent"] = state.intent == scenario["expected_intent"]

    expected_lead_info = scenario.get("expected_lead_info_contains", {})
    if expected_lead_info:
        save_lead_args = get_tool_call_args(state.messages, "save_lead")
        for field, expected_value in expected_lead_info.items():
            actual_value = str(save_lead_args.get(field) or "")
            checks[f"lead_info.{field}"] = expected_value.lower() in actual_value.lower()

    expected_tools = set(scenario.get("expected_tool_called", []))
    called_tools = get_called_tool_names(state.messages)
    checks["tool_called"] = expected_tools.issubset(called_tools)

    final_reply = extract_text(state.messages[-1].content) if state.messages else None

    return {
        "id": scenario["id"],
        "description": scenario.get("description", ""),
        "passed": all(checks.values()),
        "checks": checks,
        "final_reply": final_reply,
    }


def main():
    scenarios = load_scenarios()
    results = []

    for scenario in scenarios:
        try:
            results.append(run_scenario(scenario))
        except Exception as error:
            results.append({
                "id": scenario["id"],
                "description": scenario.get("description", ""),
                "passed": False,
                "error": str(error),
                "checks": {},
                "final_reply": None,
            })

    total = len(results)
    passed = sum(1 for r in results if r["passed"])

    print("\n=== EVAL REPORT ===")
    print(f"Total: {total}, Passed: {passed}, Failed: {total - passed}\n")

    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        print(f"[{status}] {r['id']} - {r['description']}")
        if not r["passed"]:
            if "error" in r:
                print(f"    ERROR: {r['error']}")
            for check_name, check_passed in r["checks"].items():
                if not check_passed:
                    print(f"    FAILED CHECK: {check_name}")
            print(f"    Final reply: {r['final_reply']}")

    print(f"\nAccuracy: {passed}/{total} ({passed / total * 100:.1f}%)")


if __name__ == "__main__":
    main()