from pydantic import BaseModel, ConfigDict, Field


class AgentConfig(BaseModel):
    """config/agent.yaml: пределы цикла агента."""

    model_config = ConfigDict(extra="forbid")

    # Обращений к модели на одно сообщение механика; последнее идёт без инструментов
    max_steps: int = Field(ge=1)
    # Язык ответов агента: ключ `agent.language.<язык>` в словаре текстов
    language: str = Field(min_length=1)
