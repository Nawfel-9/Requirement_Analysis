"""
LLM Client Abstraction Layer
Supports Google Gemini (Cloud).
"""
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, AsyncGenerator
from app.config import config
import json


class LLMClient(ABC):
    """Abstract base class for LLM providers."""
    
    @abstractmethod
    async def generate(
        self, 
        prompt: str, 
        stream: bool = False,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None
    ) -> Dict[str, Any] | AsyncGenerator[str, None]:
        """Generate a completion from the LLM."""
        pass
    
    @abstractmethod
    async def embed(self, text: str) -> Dict[str, Any]:
        """Generate embeddings for text."""
        pass


class MistralClient(LLMClient):
    """Mistral AI LLM client."""
    
    def __init__(self, api_key: str, model: str = "mistral-small-latest"):
        from mistralai import Mistral
        self.client = Mistral(api_key=api_key)
        self.model_name = model
        self.embed_model_name = config.embed_model
    
    async def generate(
        self, 
        prompt: str, 
        stream: bool = False,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None
    ) -> Dict[str, Any] | AsyncGenerator[str, None]:
        """
        Generate completion using Mistral.
        """
        # Prepare arguments
        kwargs = {
            "model": self.model_name,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
        }
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
            
        if stream:
            return self._stream_generator(kwargs)
        else:
            chat_response = await self.client.chat.complete_async(**kwargs)
            return {"response": chat_response.choices[0].message.content}

    async def _stream_generator(self, kwargs) -> AsyncGenerator[str, None]:
        """Helper to yield chunks from Mistral stream."""
        kwargs["stream"] = True
        stream_response = await self.client.chat.stream_async(**kwargs)
        async for chunk in stream_response:
            delta = chunk.data.choices[0].delta.content
            if delta:
                yield delta

    async def embed(self, text: str) -> Dict[str, Any]:
        """
        Generate embeddings using Mistral.
        """
        resp = await self.client.embeddings.create_async(
            model=self.embed_model_name,
            inputs=[text]
        )
        return {"embedding": resp.data[0].embedding}


def get_llm_client() -> LLMClient:
    """Factory function to get the configured LLM client."""
    if not config.mistral_api_key:
        raise ValueError("MISTRAL_API_KEY not set in environment")
        
    return MistralClient(
        api_key=config.mistral_api_key,
        model=config.mistral_model
    )
