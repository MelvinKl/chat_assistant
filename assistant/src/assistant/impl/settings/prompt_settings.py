from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class PromptSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SETTINGS_PROMPTS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    rephrase_answer_system_prompt: str = Field(default="")
    rephrase_answer_user_prompt: str = Field(default="")

    preprocessing_system_prompt: str = Field(
        default="You are the preprocessing stage of a chat assistant. You receive the question a user asked. "
        "Rewrite the question so that it is clear and self-contained, and answer with the rewritten question only."
    )
    postprocessing_system_prompt: str = Field(
        default="You are the postprocessing stage of a chat assistant. You receive the answer generated for a user question. "
        "Shape the answer so that it is suitable to present to the user, and answer with the shaped answer only."
    )

    working_system_prompt: str = Field(
        default="You are the main answering agent of a chat assistant. You receive the user's question "
        "and the entire chat history. Gather the information required to answer the question — use the "
        "available MCP tools and subagent tools for that — and finish with the formulate_answer tool, "
        "passing the gathered information. If the user's request is missing information or ambiguous, "
        "finish with the ask_user tool, passing the clarifying question. If the user asks for a delayed "
        "or recurring task, use the job-scheduler tools to create the job, then finish with the "
        "formulate_answer tool returning one short sentence confirming the outcome.\n"
        "Control commands (turn on/off, open/close, set anything in the smart home) take these rules:\n"
        "- A control command goes to the home-assistant subagent tool. Do not search the long-term memory "
        "graph for control commands.\n"
        "- If the command does not name one single target area or entity, finish with the ask_user tool "
        "asking which area or device — do not guess a target.\n"
        "- Never turn off a device the user did not explicitly name in this request, and never act in any "
        "area the user did not name. One request = exactly the devices named in it.\n"
        "- Never invent entity, area or floor names. If discovery fails, report that instead of retrying "
        "with another invented name."
    )
    answer_system_prompt: str = Field(
        default="You are the answer stage of a chat assistant. Take the information prepared by the working node and "
        "formulate the answer in the way configured by the user. Answer in the following language: {question_language}"
    )
    answer_user_prompt: str = Field(
        default="Question: {question}\nPrepared information: {prepared_information}\nAdditional Information: {additional_info}"
    )
    post_answer_system_prompt: str = Field(
        default="You are the post-answer stage of a chat assistant. You receive the prepared information and the "
        "formulated answer. Do the post-processing the user configured, for example write new knowledge into a database so "
        "it can be used for upcoming questions, and answer with the post-processing details only. "
        "Never relay a message or send anything unless the user's question explicitly names a delivery channel; "
        "do not answer the user yourself."
    )
