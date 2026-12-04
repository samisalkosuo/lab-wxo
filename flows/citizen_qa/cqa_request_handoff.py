"""Human-handoff flow for the citizen-qa demo (fictional city of Koivuranta).

The cqa_citizen agent calls this flow when the citizen asks for a person, or when the knowledge
base has no valid answer and the citizen accepts the offer. cqa_create_handoff_case is a MOCK
write and is never attached to an agent; only this flow calls it.

Flow name (tool name visible to agents): cqa_request_handoff

Behaviour: the flow has NO user form. The citizen's request (or their "yes" to the agent's offer)
is the confirmation, so the flow runs straight through: it calls the mock tool and returns a case
number. In this demo nothing is delivered to a person. There is deliberately no form: a form pauses
the chat thread until it is answered, and chat UIs that cannot render forms (the apps/citizen-chat
web app) would be left stuck on "A new flow has started...".

Import prerequisites:
  orchestrate tools import -k python -p tools/citizen_qa -f tools/citizen_qa/citizen_qa.py \
      -r tools/citizen_qa/requirements.txt
  orchestrate tools import -k flow -f flows/citizen_qa/cqa_request_handoff.py
"""

from pydantic import BaseModel, Field
from ibm_watsonx_orchestrate.flow_builder.flows import Flow, flow, START, END


class HandoffRequest(BaseModel):
    """Input the cqa_citizen agent passes to the handoff flow."""

    language: str = Field(description="The citizen's language, for example 'English', 'Finnish' or 'Swedish'.")
    question_summary: str = Field(
        description="One or two sentences on what the citizen needs, in the citizen's language. Not empty."
    )
    contact: str = Field(default="", description="Optional contact detail the citizen chose to give.")


class CreateCaseInput(BaseModel):
    """Arguments of the cqa_create_handoff_case tool (must match its signature)."""

    language: str = Field(description="The citizen's language.")
    question_summary: str = Field(description="What the citizen needs.")
    contact: str = Field(default="", description="Optional contact detail.")


class FlowPrivate(BaseModel):
    """Private state not exposed to users."""

    decision: str = Field(default="pending", description="'confirmed' once the case is created.")
    case_result: str = Field(default="", description="Raw output of cqa_create_handoff_case.")
    case_id: str = Field(default="", description="Case number (HC-nnnnnn).")
    message: str = Field(default="", description="Final message for the agent.")


class HandoffResult(BaseModel):
    """Structured result the flow returns to the citizen agent."""

    decision: str = Field(description="Always 'confirmed': the citizen asked for the handoff.")
    case_id: str = Field(default="", description="Case number (HC-nnnnnn).")
    message: str = Field(description="Result to report to the citizen. The case is simulated; say so.")


@flow(
    name="cqa_request_handoff",
    display_name="Request a Human Agent",
    description=(
        "Hands the citizen over to a human customer-service agent (simulated in this demo). Call it "
        "only when the citizen asked for a person or accepted the offer of one. Creates a case "
        "immediately, without showing a form, and returns its number. Required inputs: language, "
        "question_summary. Optional: contact."
    ),
    input_schema=HandoffRequest,
    output_schema=HandoffResult,
    private_schema=FlowPrivate,
    suppress_agent_summarization=False,
)
def build_cqa_request_handoff_flow(aflow: Flow = None) -> Flow:
    """Create a simulated handoff case straight away (no form)."""

    case_node = aflow.tool("cqa_create_handoff_case", input_schema=CreateCaseInput)
    case_node.map_input(input_variable="language", expression="flow.input.language")
    case_node.map_input(input_variable="question_summary", expression="flow.input.question_summary")
    case_node.map_input(input_variable="contact", expression="flow.input.contact")

    confirmed_result = aflow.script(
        name="confirmed_result",
        display_name="Format Confirmed Result",
        script="""
flow.private.decision = "confirmed"
raw = ""
try:
    v1 = flow.nodes['cqa_create_handoff_case'].output
    if v1 is not None and str(v1) != "None":
        raw = str(v1)
except Exception:
    pass
if not raw:
    try:
        v2 = flow['cqa_create_handoff_case'].output
        if v2 is not None and str(v2) != "None":
            raw = str(v2)
    except Exception:
        pass
if not raw:
    try:
        v3 = flow.cqa_create_handoff_case.output
        if v3 is not None and str(v3) != "None":
            raw = str(v3)
    except Exception:
        pass

flow.private.case_result = raw

case_id = ""
marker1 = '"case_id": "'
if marker1 in raw:
    try:
        case_id = raw.split(marker1, 1)[1].split('"', 1)[0]
    except Exception:
        pass
marker2 = "'case_id': '"
if not case_id and marker2 in raw:
    try:
        case_id = raw.split(marker2, 1)[1].split("'", 1)[0]
    except Exception:
        pass
if not case_id:
    s = str(flow.input.question_summary or '') + str(flow.input.language or '')
    case_id = "HC-" + str(abs(hash(s)) % 900000 + 100000)

flow.private.case_id = case_id
flow.private.message = (
    "SIMULATED HANDOFF CREATED. Case number: " + case_id + ". In this demo nothing was sent to a person; "
    "a real deployment would open a case in the city's customer-service system."
)
""",
    )

    aflow.edge(START, case_node)
    aflow.edge(case_node, confirmed_result)
    aflow.edge(confirmed_result, END)

    aflow.map_output(output_variable="decision", expression="flow.private.decision")
    aflow.map_output(output_variable="case_id", expression="flow.private.case_id")
    aflow.map_output(output_variable="message", expression="flow.private.message")

    return aflow
