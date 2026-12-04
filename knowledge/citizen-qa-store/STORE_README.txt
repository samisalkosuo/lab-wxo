cqa_store placeholder document.

The knowledge base cqa_store is the shared record store of the Citizen QA demo (fictional city of
Koivuranta). It is attached to no agent and is never searched for answers. Every record is one
extra file whose NAME carries the data (GAP_<category>_..., RES_..., DIS_..., PRO_..., HC_...,
OFF_...). The category is CITY or NOTCITY. DIS_ hides a gap from every list (a maintainer
dismissed it) and PRO_ turns a not-city gap into a valid unanswered question. This file only
exists because a knowledge base import needs at least one document. Its name matches none of the
record patterns, so the tools ignore it.
