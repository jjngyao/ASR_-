import json
from pathlib import Path
from types import SimpleNamespace

from asr_notes.agent_models import BatchOutline
from asr_notes.asr_client import RequestBudget
from asr_notes.json_agent import JsonAgent


def outline_json(title: str) -> str:
    return BatchOutline(
        title=title,
        themes=["主题"],
        sections=[
            {
                "section_id": "s0001",
                "title": "章节",
                "purpose": "说明",
                "recording_ids": ["r-1"],
                "paragraph_ids": ["r-1:p0001"],
            }
        ],
    ).model_dump_json()


class FakeCompletions:
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = outputs
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.outputs.pop(0)))]
        )


def make_agent(tmp_path: Path, outputs: list[str]):
    completions = FakeCompletions(outputs)
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    agent = JsonAgent(
        "deepseek-test",
        "deepseek-v4-pro",
        "https://api.deepseek.com",
        role="writer",
        prompt_version="writer-v1",
        workspace=tmp_path,
        budget=RequestBudget(10),
        sdk=sdk,
    )
    return agent, completions


def test_json_agent_uses_fresh_messages_for_each_call(tmp_path: Path) -> None:
    agent, completions = make_agent(tmp_path, [outline_json("一"), outline_json("二")])

    agent.create(BatchOutline, "outline-one", {"marker": "只属于第一次"})
    agent.create(BatchOutline, "outline-two", {"marker": "只属于第二次"})

    assert len(completions.calls) == 2
    assert all(len(call["messages"]) == 2 for call in completions.calls)
    second_payload = completions.calls[1]["messages"][1]["content"]
    assert "只属于第二次" in second_payload
    assert "只属于第一次" not in second_payload


def test_json_agent_repairs_invalid_json(tmp_path: Path) -> None:
    agent, completions = make_agent(tmp_path, ["not-json", outline_json("修正后")])

    result = agent.create(BatchOutline, "outline", {"handoffs": []})

    assert result.title == "修正后"
    assert len(completions.calls) == 2
    assert "修正" in completions.calls[1]["messages"][0]["content"]
    attempts = list((tmp_path / "notes" / "attempts" / "writer").glob("*.json"))
    assert len(attempts) == 2
    assert json.loads(attempts[0].read_text(encoding="utf-8"))["errors"]
