from hai.providers.providers import ProviderText, TurnResult
from hai.tool import Tool

from shuvi.agent import Agent
from shuvi.types import AgentConfig, LoopConfig, UserMessage, VerificationRecord


class _SequenceProvider(ProviderText):
    def __init__(self, turns: list[TurnResult]) -> None:
        super().__init__(name="fake", api_key="k", base_url="http://fake", model="fake", temperature=0.0)
        self._turns = list(turns)

    async def call_once(self, messages, tools=None, system_prompt=None, on_chunk=None) -> TurnResult:  # noqa: ARG002
        return self._turns.pop(0)


async def test_token_usage_last_input_tracks_final_tool_loop_call():
    async def echo(text: str) -> str:
        return text

    echo_tool = Tool(
        name="echo",
        description="echo",
        parameters={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        func=echo,
    )
    provider = _SequenceProvider(
        [
            TurnResult(
                content="",
                tool_calls=[{"id": "tc-1", "function": {"name": "echo", "arguments": '{"text": "hi"}'}}],
                finish_reason="tool_calls",
                usage={"input": 100, "output": 20, "total": 120},
            ),
            TurnResult(
                content="done",
                tool_calls=[],
                finish_reason="stop",
                usage={"input": 260, "output": 30, "total": 290},
            ),
        ]
    )
    agent = Agent(AgentConfig(provider=provider, tools=[echo_tool]))
    result = await agent.run([UserMessage(content=[{"type": "text", "text": "go"}])])

    assert result.trace.token_usage.input == 360
    assert result.trace.token_usage.output == 50
    assert result.trace.token_usage.total == 410
    assert result.trace.token_usage.last_input == 260


async def test_token_usage_last_input_tracks_last_outer_retry_and_empty_retry():
    provider = _SequenceProvider(
        [
            # First outer attempt: empty turn retried once
            TurnResult(content="", tool_calls=[], finish_reason="stop", usage={"input": 80, "output": 0, "total": 80}),
            TurnResult(
                content="draft", tool_calls=[], finish_reason="stop", usage={"input": 85, "output": 10, "total": 95}
            ),
            # Second outer attempt after verify_completion fails once
            TurnResult(
                content="final", tool_calls=[], finish_reason="stop", usage={"input": 140, "output": 15, "total": 155}
            ),
        ]
    )
    checks = [VerificationRecord(passed=False, reason="retry"), VerificationRecord(passed=True)]

    def verify(_msgs):
        return checks.pop(0)

    agent = Agent(AgentConfig(provider=provider, loop=LoopConfig(verify_completion=[verify])))
    result = await agent.run([UserMessage(content=[{"type": "text", "text": "go"}])])

    assert result.trace.token_usage.input == 305
    assert result.trace.token_usage.last_input == 140
