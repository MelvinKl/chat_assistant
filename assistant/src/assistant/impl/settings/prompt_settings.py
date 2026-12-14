from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class PromptSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SETTINGS_PROMPTS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    rephrase_question_system_prompt: str = Field(default="")
    rephrase_question_user_prompt: str = Field(default="")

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
        default="You are the working stage of a chat assistant. You receive the question a user asked. "
        "Rewrite the question so that it is clear and self-contained, and answer with the rewritten question only."
    )
    answer_system_prompt: str = Field(
        default="You are the answer stage of a chat assistant. Take the information prepared by the working stage and "
        "formulate the answer in the way configured by the user. Answer in the following language: {question_language}"
    )
    answer_user_prompt: str = Field(
        default="Question: {question}\nPrepared information: {prepared_information}\nAdditional Information: {additional_info}"
    )
    post_answer_system_prompt: str = Field(
        default="You are the post-answer stage of a chat assistant. You receive the prepared information and the "
        "formulated answer. Do the post-processing the user configured, for example write new knowledge into a database so "
        "it can be used for upcoming questions, and answer with the post-processing details only."
    )
