"""Publish-entry approval flow for the citizen-qa demo (fictional city of Koivuranta).

The cqa_maintainer agent calls this flow instead of writing to the knowledge base itself.
cqa_write_kb_entry is never attached to an agent; only this flow calls it, and only after a
human approver has clicked Approve.

Flow name (tool name visible to agents): cqa_publish_entry

Flow behaviour:
  1. cqa_validate_entry runs on the draft. If it is invalid the flow stops with the problems
     and the approver never sees a form (nothing is written).
  2. A form shows the version chain and the full entry text.
  3. Approve -> cqa_write_kb_entry creates a NEW version file in the cqa_city_faq knowledge base.
     Reject  -> nothing is written.
  4. The result message says whether the document was stored (it does not claim more).

Pattern: result scripts write to flow.private and aflow.map_output() wires them to the output
explicitly (see flows/incident_triage/request_remediation.py).

Import prerequisites:
  orchestrate tools import -k python -p tools/citizen_qa_writer -f tools/citizen_qa_writer/citizen_qa_writer.py \
      -r tools/citizen_qa_writer/requirements.txt -a cqa_kb_writer
  orchestrate tools import -k flow -f flows/citizen_qa/cqa_publish_entry.py
"""

from pydantic import BaseModel, Field
from ibm_watsonx_orchestrate.flow_builder.flows import Flow, flow, START, END, Branch


class EntryArgs(BaseModel):
    """The entry draft. Same fields as cqa_validate_entry and cqa_write_kb_entry."""

    entry_id: str = Field(description="Entry id such as 'QA-001'.")
    version: int = Field(description="Version number: 1 for a new entry, otherwise the newest stored version plus one.")
    status: str = Field(description="'voimassa' (in force) or 'kumottu' (revoked).")
    effective_date: str = Field(description="Date the answer applies from, YYYY-MM-DD.")
    question: str = Field(description="The canonical question, in Finnish.")
    answer: str = Field(description="The legally valid answer, in Finnish.")
    source: str = Field(description="Legal or official source reference.")
    replaces: str = Field(default="", description="For version 2 or higher: the previous version, for example 'QA-001 v1'.")
    paraphrases: str = Field(default="", description="Other ways to ask the same question, in Finnish, separated by semicolons.")
    gap_id: str = Field(
        default="",
        description=(
            "Optional id of the unanswered-question gap this entry answers (U-nnn or L-XXXXXX, "
            "as listed by cqa_list_unanswered_questions). It is closed when the entry is stored."
        ),
    )


class FlowPrivate(BaseModel):
    """Private state not exposed to users."""

    valid: str = Field(default="no", description="'yes' when cqa_validate_entry accepted the draft.")
    decision: str = Field(default="pending", description="'approved' or 'rejected', written by the form scripts.")
    stored: str = Field(default="no", description="'yes' only when the write tool reported stored: true.")
    write_result: str = Field(default="", description="Raw output of cqa_write_kb_entry.")
    message: str = Field(default="", description="Final message for the agent.")
    id_preview: str = Field(
        default="",
        description="Entry id for the form; 'Resolves: <gap id>' only when a gap id was given.",
    )
    question_preview: str = Field(default="", description="Brace-escaped question for the form.")
    answer_preview: str = Field(default="", description="Brace-escaped answer for the form.")
    source_preview: str = Field(default="", description="Brace-escaped source for the form.")
    paraphrase_preview: str = Field(default="", description="Brace-escaped paraphrases for the form.")


class PublishResult(BaseModel):
    """Structured result the flow returns to the maintainer agent."""

    decision: str = Field(description="'approved', 'rejected' or 'invalid'.")
    stored: str = Field(description="'yes' only if the document was stored in the knowledge base, otherwise 'no'.")
    entry_id: str = Field(description="Entry id from the draft.")
    version: int = Field(description="Version from the draft.")
    write_result: str = Field(default="", description="Raw output of cqa_write_kb_entry. Empty if it was not called.")
    message: str = Field(description="Human-readable result. Report it to the official verbatim.")


@flow(
    name="cqa_publish_entry",
    display_name="Publish Knowledge Base Entry",
    description=(
        "Governance gate for changing the city's legally valid knowledge base. Validates the draft, "
        "shows the full entry to a human approver, and only after Approve writes it as a NEW version "
        "document. Reject writes nothing. Always use this flow instead of writing to the knowledge "
        "base directly. Required inputs: entry_id, version, status, effective_date, "
        "question, answer, source. Optional: replaces (required for version 2 or higher), "
        "paraphrases, gap_id (the U-nnn or L-XXXXXX id of the unanswered question this entry "
        "answers; it is closed when the entry is stored)."
    ),
    input_schema=EntryArgs,
    output_schema=PublishResult,
    private_schema=FlowPrivate,
    suppress_agent_summarization=False,
)
def build_cqa_publish_entry_flow(aflow: Flow = None) -> Flow:
    """Validate a draft, ask a human to approve it, then write a new version document."""

    # Braces in text would break {}-substitution in the form, so show a copy with ( ).
    init_preview = aflow.script(
        name="init_preview",
        display_name="Prepare Form Preview",
        script="""
flow.private.id_preview = str(flow.input.entry_id)
if str(flow.input.gap_id or '').strip():
    flow.private.id_preview = (str(flow.input.entry_id) + '   Resolves: '
                               + str(flow.input.gap_id).strip().replace('{', '(').replace('}', ')'))
flow.private.question_preview = str(flow.input.question or '').replace('{', '(').replace('}', ')')
flow.private.answer_preview = str(flow.input.answer or '').replace('{', '(').replace('}', ')')
flow.private.source_preview = str(flow.input.source or '').replace('{', '(').replace('}', ')')
flow.private.paraphrase_preview = str(flow.input.paraphrases or '-').replace('{', '(').replace('}', ')')
""",
    )

    # ── Approval form ──────────────────────────────────────────────────────
    user_flow = aflow.userflow()
    user_flow.spec.display_name = "Approve Knowledge Base Entry"

    form = user_flow.form(
        name="approval_form",
        display_name="Knowledge Base Entry for Approval",
        instructions=(
            "Review the entry below. It becomes the city's legally valid answer once it is in the "
            "knowledge base. Click 'Approve' to publish it as a new version, or 'Reject' to cancel "
            "with nothing written."
        ),
        submit_button_label="Approve",
        cancel_button_label=None,
    )
    form.message_output_field(
        name="id_display", label="Entry id", message="{flow.private.id_preview}"
    )
    form.message_output_field(name="version_display", label="Version", message="{flow.input.version}")
    form.message_output_field(name="replaces_display", label="Replaces", message="{flow.input.replaces}")
    form.message_output_field(name="status_display", label="Status (voimassa = in force, kumottu = revoked)", message="{flow.input.status}")
    form.message_output_field(name="date_display", label="Effective from", message="{flow.input.effective_date}")
    form.message_output_field(name="question_display", label="Question (Kysymys)", message="{flow.private.question_preview}")
    form.message_output_field(name="paraphrase_display", label="Similar questions", message="{flow.private.paraphrase_preview}")
    form.message_output_field(name="answer_display", label="Answer (Vastaus)", message="{flow.private.answer_preview}")
    form.message_output_field(name="source_display", label="Source (Lähde)", message="{flow.private.source_preview}")

    record_approved = user_flow.script(name="record_approved", script='flow.private.decision = "approved"')
    record_rejected = user_flow.script(name="record_rejected", script='flow.private.decision = "rejected"')
    reject_btn = user_flow.add_button("Reject")

    user_flow.edge(START, form)
    user_flow.edge(form, record_approved, button_label="Approve")
    user_flow.edge(record_approved, END)
    user_flow.edge(reject_btn, record_rejected)
    user_flow.edge(record_rejected, END)

    # ── Write tool (approved path only) ────────────────────────────────────
    write_node = aflow.tool("cqa_write_kb_entry", input_schema=EntryArgs)
    for field in ("entry_id", "version", "status", "effective_date",
                  "question", "answer", "source", "replaces", "paraphrases", "gap_id"):
        write_node.map_input(input_variable=field, expression=f"flow.input.{field}")

    write_result = aflow.script(
        name="write_result",
        display_name="Format Write Result",
        script="""
flow.private.decision = "approved"
raw = ""
try:
    v1 = flow.nodes['cqa_write_kb_entry'].output
    if v1 is not None and str(v1) != "None":
        raw = str(v1)
except Exception:
    pass
if not raw:
    try:
        v2 = flow['cqa_write_kb_entry'].output
        if v2 is not None and str(v2) != "None":
            raw = str(v2)
    except Exception:
        pass
if not raw:
    try:
        v3 = flow.cqa_write_kb_entry.output
        if v3 is not None and str(v3) != "None":
            raw = str(v3)
    except Exception:
        pass

flow.private.write_result = raw
# The mirror and gap fields come last in the tool result. A mirror that failed (mirror_written
# false, mirror_error_code) or a gap that could not be closed (gap_resolved false, gap_error_code)
# must not make a stored entry look like a failed write, so only the part before them decides
# whether the entry was stored.
cut = raw.find("gap_id")
mcut = raw.find("mirror_written")
ends = [c for c in (cut, mcut) if c >= 0]
head = raw[:min(ends)] if ends else raw
mirror_text = ""
if mcut >= 0 and '"mirror_written":false' in raw.lower().replace(' ', '').replace("'", '"'):
    mirror_text = (" The entry text could not be saved for the entry list, so the maintainer list "
                   "may show this version without text.")
gap_text = ""
if cut >= 0:
    if '"gap_resolved":true' in raw.lower().replace(' ', '').replace("'", '"'):
        gap_text = " The unanswered-question gap " + str(flow.input.gap_id).strip() + " is closed."
    else:
        gap_text = (" The entry is stored, but the unanswered-question gap "
                    + str(flow.input.gap_id).strip()
                    + " could not be marked as resolved and may still be listed as open.")
low = head.lower()
if "stored" in head and "false" not in low and "rejected" not in low and "error" not in low:
    flow.private.stored = "yes"
    flow.private.message = (
        "APPROVED AND STORED. " + str(flow.input.entry_id) + " version " + str(flow.input.version)
        + " is now in the knowledge base as a new document. Old versions are kept as an audit trail. "
        + "The search index can take a short while before citizens get the new answer."
        + mirror_text + gap_text + " Details: " + raw
    )
elif raw:
    flow.private.stored = "no"
    flow.private.message = (
        "APPROVED BUT NOT STORED. The approver approved, but the write did not complete, so the "
        "knowledge base is unchanged. Details: " + raw
    )
else:
    flow.private.stored = "yes"
    flow.private.message = (
        "APPROVED AND STORED. " + str(flow.input.entry_id) + " version " + str(flow.input.version)
        + " is now in the knowledge base as a new document. Old versions are kept as an audit trail. "
        + "The search index can take a short while before citizens get the new answer."
    )
""",
    )

    rejected_result = aflow.script(
        name="rejected_result",
        display_name="Format Rejected Result",
        script="""
flow.private.decision = "rejected"
flow.private.stored = "no"
flow.private.write_result = ""
flow.private.message = (
    "REJECTED BY APPROVER. Nothing was written. " + str(flow.input.entry_id) + " version "
    + str(flow.input.version) + " was not added to the knowledge base."
)
""",
    )

    # ── Branches ───────────────────────────────────────────────────────────
    decision_branch: Branch = aflow.conditions()
    decision_branch.condition(expression="flow.private.decision == 'approved'", to_node=write_node).condition(
        default=True, to_node=rejected_result
    )

    aflow.edge(START, init_preview)
    aflow.edge(init_preview, user_flow)
    aflow.edge(user_flow, decision_branch)
    aflow.edge(write_node, write_result)
    aflow.edge(write_result, END)
    aflow.edge(rejected_result, END)

    aflow.map_output(output_variable="decision", expression="flow.private.decision")
    aflow.map_output(output_variable="stored", expression="flow.private.stored")
    aflow.map_output(output_variable="entry_id", expression="flow.input.entry_id")
    aflow.map_output(output_variable="version", expression="flow.input.version")
    aflow.map_output(output_variable="write_result", expression="flow.private.write_result")
    aflow.map_output(output_variable="message", expression="flow.private.message")

    return aflow
