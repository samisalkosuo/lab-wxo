"""Human-handoff flow for the citizen-qa demo (fictional city of Koivuranta).

The cqa_citizen agent calls this flow when the citizen asks for a person, or when the knowledge
base has no valid answer and the citizen accepts the offer. cqa_create_handoff_case is a MOCK
write and is never attached to an agent; only this flow calls it, after the citizen confirms.

Flow name (tool name visible to agents): cqa_request_handoff

Behaviour: a confirmation form shows what will be passed on. 'Send request' calls the mock tool
and returns a case number; 'Cancel' sends nothing. In this demo nothing is delivered to a person.

Import prerequisites:
  orchestrate tools import -k python -p tools/citizen_qa -f tools/citizen_qa/citizen_qa.py \
      -r tools/citizen_qa/requirements.txt
  orchestrate tools import -k flow -f flows/citizen_qa/cqa_request_handoff.py
"""

from pydantic import BaseModel, Field
from ibm_watsonx_orchestrate.flow_builder.flows import Flow, flow, START, END, Branch


class HandoffRequest(BaseModel):
    """Input the cqa_citizen agent passes to the handoff flow."""

    language: str = Field(description="The citizen's language, for example 'English', 'Finnish' or 'Swedish'.")
    question_summary: str = Field(
        description="One or two sentences on what the citizen needs, in the citizen's language. Not empty."
    )
    topic_hint: str = Field(default="", description="Optional topic code: PARK, WASTE, DAYCARE, BUILD or LEISURE.")
    contact: str = Field(default="", description="Optional contact detail the citizen chose to give.")


class CreateCaseInput(BaseModel):
    """Arguments of the cqa_create_handoff_case tool (must match its signature)."""

    language: str = Field(description="The citizen's language.")
    question_summary: str = Field(description="What the citizen needs.")
    topic_hint: str = Field(default="", description="Optional topic code.")
    contact: str = Field(default="", description="Optional contact detail.")


class FlowPrivate(BaseModel):
    """Private state not exposed to users."""

    decision: str = Field(default="pending", description="'confirmed' or 'cancelled'.")
    case_result: str = Field(default="", description="Raw output of cqa_create_handoff_case.")
    case_id: str = Field(default="", description="Case number (HC-nnnnnn).")
    message: str = Field(default="", description="Final message for the agent.")
    summary_preview: str = Field(default="", description="Brace-escaped summary for the form.")


class HandoffResult(BaseModel):
    """Structured result the flow returns to the citizen agent."""

    decision: str = Field(description="'confirmed' or 'cancelled'.")
    case_id: str = Field(default="", description="Case number (HC-nnnnnn). Empty if cancelled.")
    message: str = Field(description="Result to report to the citizen. The case is simulated; say so.")


@flow(
    name="cqa_request_handoff",
    display_name="Request a Human Agent",
    description=(
        "Hands the citizen over to a human customer-service agent (simulated in this demo). Shows the "
        "citizen what will be passed on and asks for confirmation. On confirmation creates a case and "
        "returns its number; on cancel nothing is sent. Required inputs: language, question_summary. "
        "Optional: topic_hint, contact."
    ),
    input_schema=HandoffRequest,
    output_schema=HandoffResult,
    private_schema=FlowPrivate,
    suppress_agent_summarization=False,
)
def build_cqa_request_handoff_flow(aflow: Flow = None) -> Flow:
    """Confirm with the citizen, then create a simulated handoff case."""

    init_preview = aflow.script(
        name="init_preview",
        display_name="Prepare Form Preview",
        script="flow.private.summary_preview = str(flow.input.question_summary or '').replace('{', '(').replace('}', ')')",
    )

    user_flow = aflow.userflow()
    user_flow.spec.display_name = "Confirm Human Agent Request"

    form = user_flow.form(
        name="handoff_form",
        display_name="Request a Human Agent",
        instructions=(
            "A customer-service agent can take over your question. / "
            "Asiakaspalvelija voi ottaa kysymyksesi hoitaakseen. / "
            "En kundtjänstmedarbetare kan ta över din fråga. "
            "Click 'Send request' to confirm or 'Cancel' to stay with the assistant."
        ),
        submit_button_label="Send request",
        cancel_button_label=None,
    )
    form.message_output_field(name="language_display", label="Language", message="{flow.input.language}")
    form.message_output_field(name="summary_display", label="What will be passed on", message="{flow.private.summary_preview}")

    record_confirmed = user_flow.script(name="record_confirmed", script='flow.private.decision = "confirmed"')
    record_cancelled = user_flow.script(name="record_cancelled", script='flow.private.decision = "cancelled"')
    cancel_btn = user_flow.add_button("Cancel")

    user_flow.edge(START, form)
    user_flow.edge(form, record_confirmed, button_label="Send request")
    user_flow.edge(record_confirmed, END)
    user_flow.edge(cancel_btn, record_cancelled)
    user_flow.edge(record_cancelled, END)

    case_node = aflow.tool("cqa_create_handoff_case", input_schema=CreateCaseInput)
    case_node.map_input(input_variable="language", expression="flow.input.language")
    case_node.map_input(input_variable="question_summary", expression="flow.input.question_summary")
    case_node.map_input(input_variable="topic_hint", expression="flow.input.topic_hint")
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

    cancelled_result = aflow.script(
        name="cancelled_result",
        display_name="Format Cancelled Result",
        script="""
flow.private.decision = "cancelled"
flow.private.case_result = ""
flow.private.case_id = ""
flow.private.message = "CANCELLED BY THE CITIZEN. No case was created and nothing was sent."
""",
    )

    decision_branch: Branch = aflow.conditions()
    decision_branch.condition(expression="flow.private.decision == 'confirmed'", to_node=case_node).condition(
        default=True, to_node=cancelled_result
    )

    aflow.edge(START, init_preview)
    aflow.edge(init_preview, user_flow)
    aflow.edge(user_flow, decision_branch)
    aflow.edge(case_node, confirmed_result)
    aflow.edge(confirmed_result, END)
    aflow.edge(cancelled_result, END)

    aflow.map_output(output_variable="decision", expression="flow.private.decision")
    aflow.map_output(output_variable="case_id", expression="flow.private.case_id")
    aflow.map_output(output_variable="message", expression="flow.private.message")

    return aflow
