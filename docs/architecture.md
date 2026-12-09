# Architecture of the extended AgriVibe

Two views: **where each service runs** (deployment) and **what happens in one `/chat` turn**. In the second
diagram, **red boxes** are Case 3 (Safety Net), **blue boxes** are Case 7 (Language Layer) and plain boxes are the
baseline. GitHub draws the diagrams from the Mermaid text, so they can be edited like code.

## 1. Services and where they run

```mermaid
flowchart LR
    farmer(["Farmer's browser"])

    subgraph server["AWS EC2 server, Docker Compose network"]
        direction LR
        fe["frontend<br/>Gradio, port 7860<br/>the only published port"]
        be["backend<br/>FastAPI + LangChain agents<br/>port 8000, one worker"]
        fs["fieldsat<br/>FastMCP server<br/>port 8001"]
        fe -->|"HTTP /chat, /feedback"| be
        be -->|"MCP over HTTP"| fs
    end

    farmer -->|"HTTP, port 7860"| fe
    be -->|"agents, translation,<br/>embeddings, moderation"| openai["OpenAI"]
    be -->|"vector search + rerank"| pinecone["Pinecone<br/>document chunks"]
    be -->|"one trace per turn"| langfuse["Langfuse Cloud"]
    fs -->|"NDVI"| copernicus["Copernicus Sentinel-2"]
    fs -->|"rain"| meteo["Open-Meteo"]
```

- **Only the frontend is public.** The security group opens port 7860, and SSH (22) from my IP only. The backend
  and FieldSat have no published ports: they are reachable only inside the Compose network, by service name
  (`http://backend:8000`, `http://fieldsat:8001/mcp`).
- **Start order:** `fieldsat` → `backend` → `frontend`; each waits until the one before is healthy.
- **Secrets** (OpenAI, Pinecone, Copernicus, Langfuse) are only in the server's `.env`, read by Compose.
- **Memory is in the backend's RAM** (conversation checkpointer and the farmer's saved field), so the backend runs
  one worker and forgets conversations when it restarts (baseline design, unchanged).
- Neither case adds a service: Case 3 and Case 7 both live inside the backend.

## 2. One `/chat` turn

```mermaid
flowchart TB
    msg(["Farmer's message"]) --> detect{"detect_language<br/>any Sinhala letter?"}

    detect -->|"no: en"| orch
    detect -->|"yes: si"| redactIn["redact_pii<br/>NIC + phone"]
    redactIn --> toEn["Translator.to_english<br/>prompt: text is data;<br/>glossary_si.json"]
    toEn -->|"translator failed"| failed["bilingual 'could not translate'<br/>no agent runs<br/>translation: failed"]
    toEn --> orch

    subgraph orchestrator["Orchestrator agent: routing and prompts unchanged"]
        direction TB
        orch["guards on the way in:<br/>OverrideCheck → InputModeration →<br/>PII nic → PII phone → call limits"]
        route["routes by question type,<br/>saves requirements and findings"]
        doseO["DoseRangeCheck<br/>on its own answers"]
        orch --> route --> doseO
    end

    orch -->|"override attempt"| refuse["polite refusal<br/>no agent called<br/>prompt_override"]

    route -->|"ask_weather_agent<br/>ask_farm_context_agent"| fsAgents["Weather and Farm Context agents<br/>ToolOutputFence, ToolErrorCounter"]
    route -->|"ask_knowledge_agent"| know["Knowledge agent, FieldOracle<br/>PassageFence: removes planted lines,<br/>records passage_injection"]
    route -->|"ask_advisory_agent<br/>decision questions"| adv["Advisory agent<br/>DoseRangeCheck"]
    fsAgents --> fieldsat[("FieldSat MCP")]
    know --> pinecone[("Pinecone")]
    route <--> memory[("central memory<br/>requirements, findings,<br/>saved field")]

    doseO --> english["English answer"]
    adv -->|"return_direct"| english

    english -->|"message was en"| final
    english -->|"message was si"| toSi["redact_pii →<br/>Translator.to_sinhala"]
    toSi --> check{"missing_numbers<br/>numbers, field IDs,<br/>citation IDs all kept?"}
    check -->|"yes"| sinhala["Sinhala answer<br/>translation: translated"]
    check -->|"no"| fallback["English answer + Sinhala note<br/>translation: english_fallback<br/>translation_number_mismatch"]
    sinhala --> final
    fallback --> final

    final["final redact_pii on answer and message"] --> response(["/chat response: answer, tools_called,<br/>requirements, findings, guardrails,<br/>trace_id, language, translation"])

    classDef case3 fill:#fee2e2,stroke:#b91c1c,color:#000
    classDef case7 fill:#dbeafe,stroke:#1d4ed8,color:#000
    class orch,doseO,know,refuse,final case3
    class detect,redactIn,toEn,failed,toSi,check,sinhala,fallback case7
```

How to read it:

- **Case 7 wraps the orchestrator** (plug-in point: `ChatService.chat` in `service/chatting.py`). An English message
  skips every blue box. A Sinhala message is redacted, translated to English, answered by the unchanged agents,
  translated back and checked. The checkpointer keeps the **English** turn, so follow-ups work as in English.
- **Case 3 guards run on the English text** (plug-in point: `core/guardrails.py`, wired in `dependencies.py`), so a
  Sinhala attack meets the same checks as an English one. `OverrideCheck` runs first because it is free and
  deterministic; the paid moderation call comes after it.
- **Two layers against a wrong dose:** the `PassageFence` removes planted lines from documents, and `DoseRangeCheck`
  (on the Advisory agent and on the orchestrator) withholds any answer above `MAX_DOSE_KG_PER_HA`.
- **NIC and phone numbers are hidden in four places:** before translation, by the orchestrator's PII guards before
  the model sees them, in the final answer and echoed message, and in everything sent to Langfuse (`redact_pii` is
  Langfuse's mask in `core/tracing.py`).
- **Langfuse:** one trace per turn holds `translate_to_english`, the `chat` span (orchestrator, guards, agents)
  and `translate_to_sinhala`; each guardrail event (`prompt_override`, `passage_injection`, `dose_out_of_range`,
  `translation_number_mismatch`, …) is a score on that trace.

Not shown, unchanged from the baseline: `/feedback`, `/ask`, `/documents`, `/search` and `/health`.
