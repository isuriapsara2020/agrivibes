from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage

from agrivibe.agents.orchestrator.memory import FarmerContext
from agrivibe.core.guardrails import record, redact_pii, start_recording
from agrivibe.core.language import detect_language
from agrivibe.core.tracing import Observability, run_config
from agrivibe.core.translation import Translator, missing_numbers
from agrivibe.models.chat import ChatResponse
from agrivibe.service.answering import current_turn


def tools_called(messages: list[BaseMessage]) -> list[str]:
    """Lists the tools the orchestrator called, in order.

    Args:
        messages: The orchestrator's messages for one turn.

    Returns:
        The tool names. A specialist's own tool calls are not here: they stay inside
        the specialist's run.
    """
    return [call["name"] for message in messages if isinstance(message, AIMessage) for call in message.tool_calls]


# Case 7: what the farmer sees when the translator fails. Written in both languages, because it can't be translated.
COULD_NOT_TRANSLATE = (
    "සමාවන්න, ඔබගේ පණිවිඩය දැන් පරිවර්තනය කිරීමට නොහැකි විය. කරුණාකර නැවත උත්සාහ කරන්න, නැතහොත් ඉංග්‍රීසියෙන් අසන්න.\n"
    "Sorry, I couldn't translate your message just now. Please try again, or ask in English."
)
ENGLISH_FALLBACK_NOTE = "පිළිතුර සිංහලට පරිවර්තනය කිරීමට නොහැකි වූ නිසා එය ඉංග්‍රීසියෙන් දක්වා ඇත.\n\n"
# Case 7, number check: "Because the numbers in the Sinhala translation didn't match the original answer, the correct
# answer is shown in English."
NUMBER_CHECK_NOTE = "සිංහල පරිවර්තනයේ අංක මුල් පිළිතුරට නොගැළපුණු නිසා, නිවැරදි පිළිතුර ඉංග්‍රීසියෙන් දක්වා ඇත.\n\n"


class ChatService:
    """Runs the farmer's messages through the orchestrator."""

    def __init__(
        self,
        orchestrator,
        tracer: BaseCallbackHandler | None = None,
        observability: Observability | None = None,
        tags: list[str] | None = None,
        translator: Translator | None = None,
    ):
        """Initializes the service.

        Args:
            orchestrator: The agent built by `build_orchestrator`.
            tracer: A callback handler to trace with, or None. Tests pass a recording one.
            observability: Langfuse, one trace per turn with a known id (Lesson 3). Takes precedence over `tracer`.
            tags: Tags for every trace, for example ["guardrails:on"].
            translator: Case 7, Sinhala <-> English around the orchestrator. None turns the Language Layer off.
        """
        self.orchestrator = orchestrator
        self.tracer = tracer
        self.observability = observability
        self.tags = tags or []
        self.translator = translator

    async def chat(self, message: str, user_id: str, thread_id: str | None = None) -> ChatResponse:
        """Sends one message to the orchestrator and returns its reply.

        Args:
            message: What the farmer wrote.
            user_id: Who wrote it. Keys the farmer's long-term memory.
            thread_id: The conversation to continue. A new one is started when empty.

        Returns:
            The reply, the tools the orchestrator called for it, and the saved requirements
            and findings.
        """
        thread_id = thread_id or str(uuid4())
        trace_id, tracer = None, self.tracer
        if self.observability is not None:
            trace_id, tracer = self.observability.new_trace()
        events = start_recording()  # guardrails and tool errors append here during the run
        # Case 7: Sinhala in -> English to the agents -> Sinhala out. The agents never see Sinhala, and the thread's
        # memory holds the English turn, so a follow-up works the same as in English.
        language = detect_language(message)
        translating = language == "si" and self.translator is not None
        translation = "translated" if translating else "none"
        question = await self._to_english(message, tracer) if translating else message
        result: dict = {}
        if question is None:  # the translator failed: no agent runs on a question nobody could read
            answer, translation = COULD_NOT_TRANSLATE, "failed"
        else:
            result = await self.orchestrator.ainvoke(
                # The empty findings clear the last question's evidence (see merge_findings).
                {"messages": [{"role": "user", "content": question}], "findings": {}},
                run_config("chat", thread_id, tracer, user_id, self.tags),
                context=FarmerContext(user_id=user_id),
            )
            answer = result["messages"][-1].text
            if translating:
                answer, translation = await self._to_sinhala(answer, tracer)
        if self.observability is not None and trace_id is not None:
            self.observability.record_events(trace_id, events)
        # Case 3: the last line of defence. The Advisory answer is return_direct, so it skips the orchestrator's
        # hooks, and `message` echoes what the farmer typed. Neither may carry a NIC or phone number.
        return ChatResponse(
            message=redact_pii(message),
            user_id=user_id,
            thread_id=thread_id,
            answer=redact_pii(answer),
            tools_called=tools_called(current_turn(result.get("messages", []))),
            requirements=result.get("requirements"),
            findings=result.get("findings") or {},
            trace_id=trace_id,
            guardrails=sorted({name for name, _ in events}),
            language=language,  # Case 7
            translation=translation,
        )

    async def _to_english(self, message: str, tracer) -> str | None:
        """The farmer's Sinhala question in English, or None when the translator fails (recorded)."""
        try:
            # Case 3 + 7: hide NIC and phone numbers before the text leaves for the translator (an OpenAI call).
            return await self.translator.to_english(redact_pii(message), tracer)
        except Exception as error:  # noqa: BLE001 - any translator failure is answered the same way
            record("translation_failed", f"to English: {type(error).__name__}: {error}")
            return None

    async def _to_sinhala(self, answer: str, tracer) -> tuple[str, str]:
        """The English answer in Sinhala. If the translator fails, or a number or field ID did not survive the
        translation (the number check), the English answer with a short Sinhala note."""
        english = redact_pii(answer)
        try:
            sinhala = await self.translator.to_sinhala(english, tracer)
        except Exception as error:  # noqa: BLE001 - the farmer still gets the agents' answer, in English
            record("translation_failed", f"to Sinhala: {type(error).__name__}: {error}")
            return ENGLISH_FALLBACK_NOTE + english, "english_fallback"
        # Case 7: a wrong number is worse than English. Every number and field ID must come through unchanged.
        missing = missing_numbers(english, sinhala)
        if missing:
            record("translation_number_mismatch", f"not in the Sinhala answer: {', '.join(missing)}")
            return NUMBER_CHECK_NOTE + english, "english_fallback"
        return sinhala, "translated"
