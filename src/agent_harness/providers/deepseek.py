import os

from openai import NOT_GIVEN, OpenAI
from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessageParam,
    ChatCompletionToolParam
)
from openai import APIError

from agent_harness.validation import require_nonblank_string
from agent_harness.providers.base import ModelError
from agent_harness.providers.errors import classify_api_error

class DeepSeekModel:

    def __init__(
            self,
            *,
            api_key: str | None = None,
            model: str | None = None,
            base_url: str = "https://api.deepseek.com",
            timeout: float = 60.0,
            max_tokens: int = 4096,
    ) -> None:
        resolved_api_key = require_nonblank_string(
            api_key or os.getenv("DEEPSEEK_API_KEY"), name="DEEPSEEK_API_KEY",
        )

        self.model = (
            model
            or os.getenv("DEEPSEEK_MODEL")
            or "deepseek-flash"
        )
        self.max_tokens = max_tokens
        self.client = OpenAI(
            api_key=resolved_api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=0, # Retry policy belongs to the agent runtime
        )
        
    def generate(
            self,
            messages: list[ChatCompletionMessageParam],
            *,
            tools: list[ChatCompletionToolParam] | None = None,
    ) -> ChatCompletion:
        if not messages:
            raise ValueError("message must not be empty.")

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools if tools else NOT_GIVEN,
                max_tokens=self.max_tokens,
                stream=False,
                extra_body={"thinking": {"type": "disabled"}}
            )
        except APIError as error:
            raise classify_api_error(error=error) from error

        if not response.choices:
            raise ModelError(
                message="Model service returned no completion choices.",
                category="invalid_response",
                retryable=False,
                status_code=None
            )

        return response

    def close(self) -> None:
        self.client.close()

def main() -> None:
    model = DeepSeekModel()
    try:
        response = model.generate(
            [
                {
                    "role": "system",
                    "content": "You are a concise and helpful assitant.",
                },
                {
                    "role": "user",
                    "content": "Reply with exactly: Connection successfully."
                },
            ]
        )
        choice = response.choices[0]
        print(f"answer: {choice.message.content}")
        print(f"finish_reason: {choice.finish_reason}")

        if response.usage is not None:
            print(f"prompt_tokens: {response.usage.prompt_tokens}")
            print(f"completion_tokens: {response.usage.completion_tokens}")

    finally:
        model.close()

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    main()
