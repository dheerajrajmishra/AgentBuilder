"""Google ADK email assistant agent definition."""

from google.adk.agents.llm_agent import Agent

from shared.config import EMAIL_AGENT_INSTRUCTION, EMAIL_TOOLS, get_model_name

root_agent = Agent(
    model=get_model_name(),
    name="email_agent",
    description="Reads emails, answers questions from inbox context, and drafts context-aware replies.",
    instruction=EMAIL_AGENT_INSTRUCTION,
    tools=EMAIL_TOOLS,
)
