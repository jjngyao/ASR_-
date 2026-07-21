from pathlib import Path
from types import SimpleNamespace

from asr_notes.asr_client import RequestBudget
from asr_notes.course_client import CourseClient
from asr_notes.course_models import (
    ChapterDraft,
    ChapterPlan,
    CourseBlueprint,
    CoursePart,
    ScoredReview,
)


class FakeCompletions:
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = outputs
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.outputs.pop(0)))]
        )


def blueprint_json() -> str:
    return CourseBlueprint(
        title="评测课程",
        audience="初学者",
        parts=[CoursePart(part_id="p01", title="评测基础", goal="理解方法", chapter_ids=["c01"])],
        chapters=[
            ChapterPlan(
                chapter_id="c01",
                part_id="p01",
                title="绝对评分法：按照统一标准评价单个回答",
                learning_goal="理解绝对评分",
                source_section_ids=["s0001"],
                required_topics=["绝对评分法"],
                suggested_blocks=["definition", "example"],
            )
        ],
        glossary_terms=["绝对评分法"],
        comparison_topics=["绝对评分法与GSB"],
    ).model_dump_json()


def make_client(tmp_path: Path, outputs: list[str]):
    completions = FakeCompletions(outputs)
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    client = CourseClient(
        api_key="deepseek-test",
        model="deepseek-v4-pro",
        base_url="https://api.deepseek.com",
        workspace=tmp_path,
        budget=RequestBudget(20),
        sdk=sdk,
    )
    return client, completions


def test_course_client_prompts_reference_style_and_marks_extensions(tmp_path: Path) -> None:
    client, completions = make_client(tmp_path, [blueprint_json()])

    client.plan_course({"sections": [{"section_id": "s0001"}]})

    prompt = completions.calls[0]["messages"][0]["content"]
    assert "概念原理到项目实操" in prompt
    assert "💡 拓展知识" in prompt
    assert "不得强制每章配图" in prompt
    assert "术语速查" in prompt
    assert "复盘清单" in prompt
    assert "自测题" in prompt


def test_chapter_review_prompt_uses_scored_reference_rubric(tmp_path: Path) -> None:
    client, completions = make_client(
        tmp_path,
        [ScoredReview(score=86, critical_issues=[], revision_requests=[]).model_dump_json()],
    )
    plan = CourseBlueprint.model_validate_json(blueprint_json()).chapters[0]
    draft = ChapterDraft(
        chapter_id="c01",
        title=plan.title,
        intro="导语",
        blocks=[],
        source_section_ids=["s0001"],
    )

    client.review_chapter(plan, draft)

    prompt = completions.calls[0]["messages"][0]["content"]
    assert "100 分" in prompt
    assert "80 分" in prompt
    assert "参考文档写法相似度" in prompt
    assert "critical_issues" in prompt
