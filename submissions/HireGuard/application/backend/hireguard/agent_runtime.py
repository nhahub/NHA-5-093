"""Dispatch approved local QA steps through CrewAI Agent tools."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ToolStep:
    name: str
    description: str
    operation: Callable[[dict[str, Any]], dict[str, Any]]


def run_role(
    *, role: str, goal: str, model: str, tools: list[ToolStep], on_tool_used: Callable[[ToolStep], None],
) -> dict[str, Any]:
    """Run a role's tools synchronously and return their merged local context."""
    if not tools:
        return {}

    from crewai import Agent, BaseLLM
    from crewai.tools import BaseTool
    from crewai.utilities.string_utils import sanitize_tool_name
    from pydantic import BaseModel, ConfigDict

    steps = tuple(tools)
    names = [sanitize_tool_name(step.name) for step in steps]
    if not all(names) or len(set(names)) != len(steps):
        raise ValueError("CrewAI tool names must be nonempty and distinct.")

    context: dict[str, Any] = {}
    requested = 0
    completed = 0
    failure: Exception | None = None

    class NoArguments(BaseModel):
        model_config = ConfigDict(extra="forbid")

    class LocalStep(BaseTool):
        def _run(self) -> str:
            nonlocal completed, failure
            if failure is not None:
                return "Role stopped."
            if completed >= len(steps) or requested != completed + 1 or self.name != names[completed]:
                failure = RuntimeError("CrewAI dispatched a tool out of order.")
                return "Role stopped."

            step = steps[completed]
            try:
                output = step.operation(context.copy())
                if not isinstance(output, dict):
                    raise TypeError("A local QA tool must return a dictionary.")
                context.update(output)
                on_tool_used(step)
            except Exception as exc:
                # Keep domain data and exception details out of CrewAI transcripts.
                failure = exc
                return "Role stopped."
            completed += 1
            return "Step completed."

    class OrderedToolModel(BaseLLM):
        def supports_function_calling(self) -> bool:
            return True

        def call(self, messages, tools=None, **kwargs):
            nonlocal requested, failure
            if failure is not None:
                return "Role stopped."
            if completed == len(steps):
                return "Role completed."
            if requested != completed or not tools:
                failure = RuntimeError("CrewAI did not dispatch the requested tool.")
                return "Role stopped."

            name = names[requested]
            requested += 1
            return [{
                "id": f"local-step-{requested}",
                "type": "function",
                "function": {"name": name, "arguments": "{}"},
            }]

    agent = Agent(
        role=role,
        goal=goal,
        backstory="Executes the assigned local QA steps in their approved order.",
        llm=OrderedToolModel(model=model),
        tools=[
            LocalStep(name=name, description=step.description, args_schema=NoArguments, max_usage_count=1)
            for name, step in zip(names, steps, strict=True)
        ],
        allow_delegation=False,
        cache=False,
        max_iter=len(steps) + 1,
        max_retry_limit=0,
        verbose=False,
    )
    try:
        agent.kickoff(goal)
    except Exception:
        if failure is None:
            raise
    if failure is not None:
        raise failure
    if completed != len(steps):
        raise RuntimeError("CrewAI did not complete the assigned tool sequence.")
    return context
